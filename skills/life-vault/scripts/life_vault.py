#!/usr/bin/env python3
"""Life Vault MVP CLI.

Standard-library helper for private fact capture, evidence copying, SQLite FTS
indexing, alias management, search, and correction history.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import tempfile
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


DEFAULT_CONFIG: Dict[str, Any] = {
    "version": 1,
    "defaultLocale": "en",
    "defaultAccessScope": "private-only",
    "confirmationPolicy": "silent_for_explicit_alias",
    "onboarding": {
        "completed": False,
        "requiresAliasConfirmation": True,
        "requiresBudgetConfirmation": True,
    },
    "languagePreference": {
        "followUserMessage": True,
        "persistOnlyOnExplicitRequest": True,
    },
    "retrievalPolicy": {
        "naturalQueriesRequireSpecialCommand": False,
        "preferStructuredFacts": True,
        "fallbackToExtractedText": True,
        "groupChatRequiresRequesterScope": True,
        "maxDefaultAnswerRecords": 3,
    },
    "enrichmentPolicy": {
        "autoEnrich": False,
        "owner": "agent",
        "maxEvidenceBytes": 20 * 1024 * 1024,
        "autoEnrichPdfMaxPages": 5,
        "pdfNativeTextMaxChars": 80000,
        "llmInputMaxChars": 30000,
        "maxRenderedTiles": 20,
        "maxModelCallsPerEvidence": 20,
    },
    "localRulePromotionPolicy": {
        "autoShadow": {
            "enabled": True,
            "toShadowMinAccepted": 2,
            "allowedSignalPrefixes": ["provider:", "content:"],
            "denyCaptionOnly": True,
        },
        "autoActive": {
            "enabled": True,
            "allowedProviders": [],
            "minUniqueEvidence": 3,
            "minShadowMatches": 3,
            "shadowAgreementRate": 1.0,
            "maxShadowDisagreements": 0,
            "requireRegressionMatrixPass": True,
            "requireDocumentSignalOnly": True,
            "denyCaptionOnly": True,
            "writeRollbackSnapshot": True,
        },
    },
    "captureAliases": [],
    "languagePacks": {
        "en": [
            {"text": "save to vault", "mode": "prefix", "intent": "life_vault.capture"},
            {"text": "life vault", "mode": "prefix", "intent": "life_vault.capture"},
        ],
    },
}


SEPARATORS = set([" ", "\t", "\n", ":", "-"])


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value or "")
    normalized = re.sub(r"\s+", " ", normalized.strip())
    return normalized


def comparable(value: str) -> str:
    return normalize_text(value).casefold()


def vault_paths(vault_dir: Path) -> Dict[str, Path]:
    return {
        "root": vault_dir,
        "records": vault_dir / "records",
        "assets": vault_dir / "assets",
        "config": vault_dir / "config.json",
        "db": vault_dir / "index.sqlite",
    }


def load_config(vault_dir: Path) -> Dict[str, Any]:
    path = vault_paths(vault_dir)["config"]
    if not path.exists():
        return json.loads(json.dumps(DEFAULT_CONFIG))
    with path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    merged = json.loads(json.dumps(DEFAULT_CONFIG))
    merged.update(config)
    merged.setdefault("captureAliases", [])
    merged.setdefault("languagePacks", DEFAULT_CONFIG["languagePacks"])
    for key in ("onboarding", "languagePreference", "retrievalPolicy", "enrichmentPolicy"):
        default_section = json.loads(json.dumps(DEFAULT_CONFIG[key]))
        default_section.update(merged.get(key) or {})
        merged[key] = default_section
    return merged


def save_config(vault_dir: Path, config: Dict[str, Any]) -> None:
    path = vault_paths(vault_dir)["config"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def connect_db(vault_dir: Path) -> sqlite3.Connection:
    con = sqlite3.connect(vault_paths(vault_dir)["db"])
    con.row_factory = sqlite3.Row
    return con


def init_db(vault_dir: Path) -> None:
    with connect_db(vault_dir) as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS records (
              rowid INTEGER PRIMARY KEY,
              id TEXT NOT NULL UNIQUE,
              title TEXT NOT NULL,
              category TEXT NOT NULL,
              facts_json TEXT NOT NULL,
              source_json TEXT NOT NULL,
              evidence_json TEXT NOT NULL,
              confidence TEXT NOT NULL,
              tags_json TEXT NOT NULL,
              validity_json TEXT NOT NULL,
              access_scope TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              record_path TEXT NOT NULL,
              search_text TEXT NOT NULL
            )
            """
        )
        con.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS record_fts
            USING fts5(id UNINDEXED, title, category, tags, search_text)
            """
        )


def ensure_vault(vault_dir: Path) -> Dict[str, Path]:
    paths = vault_paths(vault_dir)
    paths["records"].mkdir(parents=True, exist_ok=True)
    paths["assets"].mkdir(parents=True, exist_ok=True)
    if not paths["config"].exists():
        save_config(vault_dir, DEFAULT_CONFIG)
    init_db(vault_dir)
    return paths


def iter_aliases(config: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    for alias in config.get("captureAliases", []):
        item = dict(alias)
        item["_source"] = "user"
        yield item
    for locale, aliases in config.get("languagePacks", {}).items():
        for alias in aliases:
            item = dict(alias)
            item.setdefault("locale", locale)
            item["_source"] = "language-pack"
            yield item


def match_alias(text: str, config: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], str]]:
    normalized = normalize_text(text)
    probe = comparable(normalized)
    aliases = sorted(iter_aliases(config), key=lambda item: len(item.get("text", "")), reverse=True)
    for alias in aliases:
        if alias.get("mode", "prefix") != "prefix":
            continue
        raw_alias = alias.get("text", "")
        alias_probe = comparable(raw_alias)
        if not alias_probe or not probe.startswith(alias_probe):
            continue
        rest = normalized[len(normalize_text(raw_alias)) :]
        if rest and rest[0] not in SEPARATORS:
            continue
        rest = rest.lstrip(" \t\n:-")
        return alias, rest
    return None


def add_alias(vault_dir: Path, text: str, locale: str, intent: str = "life_vault.capture") -> Dict[str, Any]:
    ensure_vault(vault_dir)
    config = load_config(vault_dir)
    alias = {"text": normalize_text(text), "locale": locale, "mode": "prefix", "intent": intent}
    existing = [
        a
        for a in config.get("captureAliases", [])
        if comparable(a.get("text", "")) == comparable(alias["text"]) and a.get("locale") == locale
    ]
    if not existing:
        config.setdefault("captureAliases", []).append(alias)
        save_config(vault_dir, config)
    return alias


def make_record_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"lv_{stamp}_{uuid.uuid4().hex[:8]}"


def infer_category(text: str) -> str:
    lowered = comparable(text)
    if any(word in lowered for word in ["bulb", "light", "lighting"]):
        return "home.lighting"
    if any(word in lowered for word in ["kitchen"]):
        return "home.kitchen"
    if any(word in lowered for word in ["cat food", "pet food"]):
        return "pet.food"
    if any(word in lowered for word in ["receipt", "invoice", "warranty"]):
        return "document.purchase"
    if any(word in lowered for word in ["screw", "anchor", "bolt"]):
        return "home.repair.material"
    return "general.fact"


def make_title(text: str, category: str) -> str:
    cleaned = normalize_text(text)
    if len(cleaned) <= 48:
        return cleaned
    return f"{cleaned[:45]}..."


def extract_facts(text: str) -> Dict[str, Any]:
    normalized = normalize_text(text)
    facts: Dict[str, Any] = {"raw_text": normalized}
    socket = re.search(r"\b(E12|E14|E26|E27|GU10|GU5\.3|MR16|B22)\b", normalized, flags=re.I)
    if socket:
        facts["socket"] = socket.group(1).upper()
    power = re.search(r"\b(\d+(?:\.\d+)?)\s*W\b", normalized, flags=re.I)
    if power:
        facts["power"] = f"{power.group(1)}W"
    price = re.search(r"(?:(THB|USD|\$|CNY|RMB)\s*)?(\d+(?:[,.]\d{3})*(?:\.\d{1,2})?)\s*(THB|USD|CNY|RMB)?", normalized, flags=re.I)
    if price:
        amount = price.group(2).replace(",", "")
        currency = price.group(1) or price.group(3)
        if currency:
            facts["price"] = {"amount": amount, "currency": currency}
    if re.search(r"warm white", normalized, flags=re.I):
        facts["color"] = "warm white"
    elif re.search(r"cool white", normalized, flags=re.I):
        facts["color"] = "cool white"
    return facts


def iter_fact_values(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, (int, float, bool)):
        yield str(value)
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_fact_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_fact_values(item)


def extract_tags(text: str, facts: Dict[str, Any], category: str) -> List[str]:
    tags = set(category.split("."))
    for value in iter_fact_values(facts):
        if value != facts.get("raw_text"):
            tags.add(value)
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9._-]{1,}", text):
        tags.add(token)
    for token in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        tags.add(token)
    for token in re.findall(r"[\u0E00-\u0E7F]{3,}", text):
        tags.add(token)
    return sorted(tags)


def merge_tags(*tag_groups: Iterable[str]) -> List[str]:
    tags = set()
    for group in tag_groups:
        for tag in group:
            value = normalize_text(str(tag))
            if value:
                tags.add(value)
    return sorted(tags)


def is_enrichment_active(enrichment: Dict[str, Any]) -> bool:
    return enrichment.get("status", "active") == "active"


def active_enrichments(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [item for item in record.get("enrichments", []) if is_enrichment_active(item)]


def tags_for_record(record: Dict[str, Any]) -> List[str]:
    category = record.get("category", "general.fact")
    tags: List[Iterable[str]] = [extract_tags(record.get("facts", {}).get("raw_text", ""), record.get("facts", {}), category)]
    for enrichment in active_enrichments(record):
        facts = enrichment.get("extractedFacts", {})
        text = enrichment.get("extractedText", "")
        if isinstance(facts, dict):
            tags.append(extract_tags(text, facts, category))
        else:
            tags.append(extract_tags(text, {}, category))
    return merge_tags(*tags)


def parse_fact_patches(items: List[str]) -> Dict[str, str]:
    facts: Dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(f"Fact patch must be key=value: {item}")
        key, value = item.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"Fact key is empty: {item}")
        facts[key] = normalize_text(value)
    return facts


def copy_evidence(vault_dir: Path, record_id: str, evidence_paths: List[str]) -> List[Dict[str, Any]]:
    copied: List[Dict[str, Any]] = []
    if not evidence_paths:
        return copied
    dest_dir = vault_paths(vault_dir)["assets"] / record_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    for item in evidence_paths:
        source = Path(item).expanduser()
        if not source.exists() or not source.is_file():
            raise FileNotFoundError(f"Evidence file not found: {source}")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        dest = dest_dir / source.name
        if dest.exists():
            dest = dest_dir / f"{source.stem}-{digest[:8]}{source.suffix}"
        shutil.copy2(source, dest)
        copied.append(
            {
                "type": "file",
                "path": str(dest),
                "originalPath": str(source),
                "sha256": digest,
                "capturedAt": now_iso(),
            }
        )
    return copied


def record_search_text(record: Dict[str, Any]) -> str:
    parts = [
        record.get("title", ""),
        record.get("category", ""),
        json.dumps(record.get("facts", {}), ensure_ascii=False),
        json.dumps(active_enrichments(record), ensure_ascii=False),
        " ".join(record.get("tags", [])),
    ]
    return "\n".join(parts)


@contextmanager
def writer_lock(root: Path):
    """Local SQLite lock shared by the hook CLI and Agent; never held over inference."""
    root.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(root / ".intake-lock.sqlite", timeout=15)
    try:
        con.execute("BEGIN IMMEDIATE")
        yield
    finally:
        con.close()


def write_record(vault_dir: Path, record: Dict[str, Any]) -> Path:
    path = vault_paths(vault_dir)["records"] / f"{record['id']}.json"
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".record-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return path


def index_record(vault_dir: Path, record: Dict[str, Any], path: Path) -> None:
    search_text = record_search_text(record)
    tags = " ".join(record.get("tags", []))
    with connect_db(vault_dir) as con:
        con.execute("DELETE FROM records WHERE id = ?", (record["id"],))
        con.execute("DELETE FROM record_fts WHERE id = ?", (record["id"],))
        cur = con.execute(
            """
            INSERT INTO records (
              id, title, category, facts_json, source_json, evidence_json,
              confidence, tags_json, validity_json, access_scope, created_at,
              updated_at, record_path, search_text
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"],
                record["title"],
                record["category"],
                json.dumps(record["facts"], ensure_ascii=False, sort_keys=True),
                json.dumps(record["source"], ensure_ascii=False, sort_keys=True),
                json.dumps(record["evidence"], ensure_ascii=False, sort_keys=True),
                record["confidence"],
                json.dumps(record["tags"], ensure_ascii=False),
                json.dumps(record["validity"], ensure_ascii=False, sort_keys=True),
                record["accessScope"],
                record["createdAt"],
                record["updatedAt"],
                str(path),
                search_text,
            ),
        )
        con.execute(
            "INSERT INTO record_fts(rowid, id, title, category, tags, search_text) VALUES (?, ?, ?, ?, ?, ?)",
            (cur.lastrowid, record["id"], record["title"], record["category"], tags, search_text),
        )


def capture(
    vault_dir: Path,
    text: str,
    title: Optional[str] = None,
    locale: Optional[str] = None,
    message_id: Optional[str] = None,
    confidence: str = "medium",
    evidence_paths: Optional[List[str]] = None,
    access_scope: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_vault(vault_dir)
    config = load_config(vault_dir)
    alias_match = match_alias(text, config)
    alias_info: Optional[Dict[str, Any]] = None
    body = normalize_text(text)
    if alias_match:
        alias_info, body = alias_match
    if not body:
        raise ValueError("Capture text is empty after alias parsing")
    # Close a hook/agent race after the hook's preflight duplicate check.
    if message_id and config["enrichmentPolicy"].get("owner") == "agent":
        hashes = {hashlib.sha256(Path(f).expanduser().read_bytes()).hexdigest() for f in evidence_paths or []}
        for file in (vault_dir / "records").glob("*.json"):
            prior = load_record(file)
            if prior.get("validity", {}).get("archived") or prior.get("accessScope") != (access_scope or config.get("defaultAccessScope")):
                continue
            old = {item["sha256"] for item in prior.get("evidence", [])}
            if (hashes and hashes <= old) or (not hashes and prior.get("source", {}).get("messageId") == message_id):
                return prior
    category = infer_category(body)
    facts = extract_facts(body)
    tags = extract_tags(body, facts, category)
    record_id = make_record_id()
    timestamp = now_iso()
    record = {
        "id": record_id,
        "title": title or make_title(body, category),
        "category": category,
        "facts": facts,
        "source": {
            "type": "user_text",
            "locale": locale or (alias_info or {}).get("locale") or config.get("defaultLocale", "en"),
            "messageId": message_id,
            "capturedAt": timestamp,
            "alias": (alias_info or {}).get("text"),
        },
        "evidence": copy_evidence(vault_dir, record_id, evidence_paths or []),
        "confidence": confidence,
        "tags": tags,
        "validity": {"expires": False},
        "accessScope": access_scope or config.get("defaultAccessScope", "private-only"),
        "history": [],
        "createdAt": timestamp,
        "updatedAt": timestamp,
    }
    path = write_record(vault_dir, record)
    index_record(vault_dir, record, path)
    return record


QUERY_INTENT_STOPWORDS = [
    "find",
    "search",
    "show",
    "lookup",
    "look up",
    "record",
    "records",
    "saved",
    "previous",
    "earlier",
    "please",
    "my",
    "the",
    "a",
    "an",
]


def append_unique(values: List[str], value: str) -> None:
    normalized = normalize_text(value)
    if normalized and normalized not in values:
        values.append(normalized)


def add_date_variants(terms: List[str], year: str, month: str, day: str) -> None:
    y = int(year)
    m = int(month)
    d = int(day)
    append_unique(terms, f"{y:04d}-{m:02d}-{d:02d}")
    append_unique(terms, f"{d}/{m}/{y:04d}")
    append_unique(terms, f"{d:02d}/{m:02d}/{y:04d}")
    append_unique(terms, f"{y:04d}.{m}.{d}")


def query_terms(query: str) -> List[str]:
    normalized = normalize_text(query)
    terms: List[str] = []

    for match in re.finditer(r"(?<!\d)(20\d{2})[./-](\d{1,2})[./-](\d{1,2})(?!\d)", normalized):
        add_date_variants(terms, match.group(1), match.group(2), match.group(3))
    for match in re.finditer(r"(?<!\d)(\d{1,2})[/-](\d{1,2})[/-](20\d{2})(?!\d)", normalized):
        add_date_variants(terms, match.group(3), match.group(2), match.group(1))

    cleaned = normalized
    for stopword in sorted(QUERY_INTENT_STOPWORDS, key=len, reverse=True):
        cleaned = cleaned.replace(stopword, " ")
    cleaned = normalize_text(cleaned)

    for token in re.findall(
        r"[A-Za-z]+[A-Za-z0-9_+.-]*|\d+(?:[./:-]\d+)*",
        cleaned,
        flags=re.UNICODE,
    ):
        if token in QUERY_INTENT_STOPWORDS:
            continue
        append_unique(terms, token)

    return terms


def fts_quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def fts_query(query: str) -> str:
    tokens = query_terms(query)
    if not tokens:
        return ""
    return " OR ".join(fts_quote(token) for token in tokens)


def row_search_haystack(row: sqlite3.Row) -> str:
    return "\n".join(
        [
            row["title"] or "",
            row["category"] or "",
            row["search_text"] or "",
        ]
    ).casefold()


def query_term_weight(term: str) -> int:
    if re.fullmatch(r"\d{4}[-.]\d{1,2}[-.]\d{1,2}", term):
        return 12
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", term):
        return 12
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_+.-]{2,}", term):
        return 8
    if re.fullmatch(r"\d{5,}", term):
        return 6
    if re.fullmatch(r"[\u4e00-\u9fff]{2,}", term):
        return 2
    return 1


def query_fallback_score(row: sqlite3.Row, raw_query: str, terms: List[str]) -> int:
    haystack = row_search_haystack(row)
    score = 0
    phrase = normalize_text(raw_query).casefold()
    if phrase and phrase in haystack:
        score += 20
    for term in terms:
        folded = term.casefold()
        if folded and folded in haystack:
            score += query_term_weight(term)
    return score


def row_to_result(row: sqlite3.Row) -> Dict[str, Any]:
    result = {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "facts": json.loads(row["facts_json"]),
        "evidence": json.loads(row["evidence_json"]),
        "confidence": row["confidence"],
        "tags": json.loads(row["tags_json"]),
        "accessScope": row["access_scope"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "recordPath": row["record_path"],
    }
    try:
        full_record = load_record(Path(row["record_path"]))
        for key in ["source", "validity", "history", "enrichments"]:
            if key in full_record:
                result[key] = full_record[key]
        if "enrichments" in full_record:
            result["activeEnrichments"] = active_enrichments(full_record)
    except Exception:
        pass
    return result


def search(vault_dir: Path, query: str, limit: int = 5) -> List[Dict[str, Any]]:
    ensure_vault(vault_dir)
    seen = set()
    results: List[Dict[str, Any]] = []
    with connect_db(vault_dir) as con:
        fts = fts_query(query)
        if fts:
            try:
                rows = con.execute(
                    """
                    SELECT r.* FROM record_fts f
                    JOIN records r ON r.rowid = f.rowid
                    WHERE record_fts MATCH ?
                    ORDER BY bm25(record_fts)
                    LIMIT ?
                    """,
                    (fts, max(limit * 10, 50)),
                ).fetchall()
                scored_rows = [
                    (query_fallback_score(row, query, query_terms(query)), row)
                    for row in rows
                ]
                scored_rows = [
                    item
                    for item in scored_rows
                    if item[0] > 0
                ]
                scored_rows.sort(key=lambda item: -item[0])
                for _, row in scored_rows:
                    if row["id"] not in seen:
                        results.append(row_to_result(row))
                        seen.add(row["id"])
                        if len(results) >= limit:
                            break
            except sqlite3.OperationalError:
                pass
        if len(results) < limit:
            terms = query_terms(query)
            rows = con.execute("SELECT * FROM records ORDER BY updated_at DESC").fetchall()
            scored_rows = [
                (query_fallback_score(row, query, terms), row)
                for row in rows
            ]
            scored_rows = [
                item
                for item in scored_rows
                if item[0] > 0
            ]
            scored_rows.sort(key=lambda item: -item[0])
            for _, row in scored_rows:
                if row["id"] not in seen:
                    results.append(row_to_result(row))
                    seen.add(row["id"])
                    if len(results) >= limit:
                        break
    return results


def load_record(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve_record_path(vault_dir: Path, record_id: Optional[str], query: Optional[str]) -> Tuple[str, Path]:
    ensure_vault(vault_dir)
    if not record_id:
        if not query:
            raise ValueError("Provide --record-id or --query")
        matches = search(vault_dir, query, limit=1)
        if not matches:
            raise ValueError(f"No record found for query: {query}")
        record_id = matches[0]["id"]
    path = vault_paths(vault_dir)["records"] / f"{record_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Record not found: {record_id}")
    return record_id, path


def update_record(
    vault_dir: Path,
    record_id: Optional[str],
    query: Optional[str],
    facts: List[str],
    title: Optional[str] = None,
) -> Dict[str, Any]:
    record_id, path = resolve_record_path(vault_dir, record_id, query)
    record = load_record(path)
    timestamp = now_iso()
    changes = []
    if title is not None:
        next_title = normalize_text(title)
        if not next_title:
            raise ValueError("Title cannot be empty")
        old_title = record.get("title")
        if next_title != old_title:
            record["title"] = next_title
            changes.append({"field": "title", "old": old_title, "new": next_title})
    for key, value in parse_fact_patches(facts).items():
        old = record.setdefault("facts", {}).get(key)
        record["facts"][key] = value
        changes.append({"field": f"facts.{key}", "old": old, "new": value})
    if not changes:
        raise ValueError("Provide --title or at least one --fact update")
    record.setdefault("history", []).append({"at": timestamp, "changes": changes})
    record["updatedAt"] = timestamp
    record["tags"] = tags_for_record(record)
    write_record(vault_dir, record)
    index_record(vault_dir, record, path)
    return record


def attach_evidence(
    vault_dir: Path,
    record_id: Optional[str],
    query: Optional[str],
    evidence_paths: List[str],
) -> Dict[str, Any]:
    if not evidence_paths:
        raise ValueError("Provide at least one --evidence")
    record_id, path = resolve_record_path(vault_dir, record_id, query)
    record = load_record(path)
    existing = record.setdefault("evidence", [])
    existing_shas = {item.get("sha256") for item in existing if item.get("sha256")}
    existing_originals = {
        str(Path(item.get("originalPath")).expanduser())
        for item in existing
        if item.get("originalPath")
    }
    new_paths: List[str] = []
    for item in evidence_paths:
        source = Path(item).expanduser()
        if not source.exists() or not source.is_file():
            raise FileNotFoundError(f"Evidence file not found: {source}")
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest in existing_shas or str(source) in existing_originals:
            continue
        new_paths.append(str(source))
        existing_shas.add(digest)
        existing_originals.add(str(source))
    if not new_paths:
        return record

    timestamp = now_iso()
    added = copy_evidence(vault_dir, record_id, new_paths)
    existing.extend(added)
    record.setdefault("history", []).append(
        {
            "at": timestamp,
            "changes": [
                {
                    "field": "evidence",
                    "old": None,
                    "new": [
                        {
                            "path": item.get("path"),
                            "originalPath": item.get("originalPath"),
                            "sha256": item.get("sha256"),
                            "type": item.get("type"),
                        }
                        for item in added
                    ],
                }
            ],
        }
    )
    record["updatedAt"] = timestamp
    record["tags"] = tags_for_record(record)
    write_record(vault_dir, record)
    index_record(vault_dir, record, path)
    return record


def update_enrichment_summary(
    vault_dir: Path,
    record_id: Optional[str],
    query: Optional[str],
    enrichment_id: Optional[str],
    summary: str,
) -> Dict[str, Any]:
    record_id, path = resolve_record_path(vault_dir, record_id, query)
    record = load_record(path)
    summary_text = normalize_text(summary or "")
    if not summary_text:
        raise ValueError("Summary cannot be empty")
    enrichments = record.get("enrichments") or []
    target = None
    if enrichment_id:
        for enrichment in enrichments:
            if enrichment.get("id") == enrichment_id:
                target = enrichment
                break
    else:
        for enrichment in reversed(enrichments):
            if is_enrichment_active(enrichment):
                target = enrichment
                break
    if not target:
        raise ValueError("No matching enrichment found")
    old_summary = target.get("summary")
    if old_summary == summary_text:
        return record
    timestamp = now_iso()
    target["summary"] = summary_text
    record.setdefault("history", []).append(
        {
            "at": timestamp,
            "changes": [
                {
                    "field": f"enrichments.{target.get('id')}.summary",
                    "old": old_summary,
                    "new": summary_text,
                }
            ],
        }
    )
    record["updatedAt"] = timestamp
    record["tags"] = tags_for_record(record)
    write_record(vault_dir, record)
    index_record(vault_dir, record, path)
    return record


def find_evidence(record: Dict[str, Any], evidence_path: Optional[str], evidence_sha: Optional[str]) -> Optional[Dict[str, Any]]:
    evidence_items = record.get("evidence") or []
    if not evidence_items:
        return None
    if evidence_sha:
        for item in evidence_items:
            if item.get("sha256") == evidence_sha:
                return item
    if evidence_sha:
        return None
    if evidence_path:
        target = str(Path(evidence_path).expanduser())
        for item in evidence_items:
            paths = [item.get("path"), item.get("originalPath")]
            if any(path_value and str(Path(path_value).expanduser()) == target for path_value in paths):
                return item
        for item in evidence_items:
            paths = [item.get("path"), item.get("originalPath")]
            if any(path_value and Path(path_value).name == Path(target).name for path_value in paths):
                return item
    if len(evidence_items) == 1:
        return evidence_items[0]
    return None


def load_json_arg(value: Optional[str], field_name: str) -> Optional[Dict[str, Any]]:
    if not value:
        return None
    try:
        payload = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{field_name} must be valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{field_name} must be a JSON object")
    return payload


def source_evidence_matches(left: Optional[Dict[str, Any]], right: Optional[Dict[str, Any]]) -> bool:
    if not left or not right:
        return False
    left_sha = left.get("sha256")
    right_sha = right.get("sha256")
    if left_sha and right_sha and left_sha == right_sha:
        return True
    for left_key in ["path", "originalPath"]:
        for right_key in ["path", "originalPath"]:
            left_path = left.get(left_key)
            right_path = right.get(right_key)
            if left_path and right_path and str(Path(left_path).expanduser()) == str(Path(right_path).expanduser()):
                return True
    return False


def replacement_candidate_matches(existing: Dict[str, Any], new_enrichment: Dict[str, Any]) -> bool:
    if not is_enrichment_active(existing):
        return False
    if not source_evidence_matches(existing.get("sourceEvidence"), new_enrichment.get("sourceEvidence")):
        return False
    existing_facts = existing.get("extractedFacts", {})
    new_facts = new_enrichment.get("extractedFacts", {})
    existing_schema = existing_facts.get("schemaVersion") if isinstance(existing_facts, dict) else None
    new_schema = new_facts.get("schemaVersion") if isinstance(new_facts, dict) else None
    if new_schema:
        if new_schema == "document-v1":
            return True
        return existing_schema in (None, "", new_schema)
    return existing.get("extractor", {}).get("name") == new_enrichment.get("extractor", {}).get("name")


def compact(value: Any) -> Any:
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for key, item in value.items():
            cleaned = compact(item)
            if cleaned not in (None, "", [], {}):
                out[key] = cleaned
        return out
    if isinstance(value, list):
        return [item for item in (compact(entry) for entry in value) if item not in (None, "", [], {})]
    return value


def first_nonempty(*values: Any) -> Optional[Any]:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def normalize_document_kind(facts: Dict[str, Any], text: str) -> str:
    raw_kind = facts.get("document", {}).get("kind") if isinstance(facts.get("document"), dict) else None
    if raw_kind:
        return str(raw_kind).strip().lower().replace("-", "_").replace(" ", "_")
    if facts.get("restaurantReceipt"):
        return "restaurant_receipt"
    if facts.get("retailReceipt") or facts.get("schemaVersion") == "receipt-v1":
        return "receipt"
    for key, kind in [
        ("travelItinerary", "travel_itinerary"),
        ("travelItineraryDraft", "travel_itinerary"),
        ("hotelBooking", "hotel_booking"),
        ("hotelBookingDraft", "hotel_booking"),
        ("warranty", "warranty"),
        ("warrantyDraft", "warranty"),
        ("utilityBill", "utility_bill"),
        ("utilityBillDraft", "utility_bill"),
    ]:
        if facts.get(key):
            return kind
    haystack = f"{json.dumps(facts, ensure_ascii=False)}\n{text}".lower()
    if re.search(r"boarding pass|flight|itinerary|pnr|booking reference|airline|rail|train", haystack):
        return "travel_itinerary"
    if re.search(r"hotel|check-?in|check-?out|room type|reservation", haystack):
        return "hotel_booking"
    if re.search(r"warranty|serial number|model number", haystack):
        return "warranty"
    if re.search(r"tax invoice|receipt|subtotal|grand total|vat|qr code|cash", haystack):
        return "receipt"
    return "unknown"


def amount_row(kind: str, value: Any, currency: Any, extra: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    if value in (None, "", [], {}):
        return None
    return compact({"type": kind, "value": str(value), "currency": currency, **(extra or {})})


def build_document_envelope(facts: Dict[str, Any], text: str) -> Dict[str, Any]:
    existing = facts.get("documentEnvelope")
    if isinstance(existing, dict) and existing.get("schemaVersion") == "document-v1":
        return compact({**existing, "schemaVersion": "document-v1"})
    document = facts.get("document") if isinstance(facts.get("document"), dict) else {}
    raw_amounts = facts.get("amounts") if isinstance(facts.get("amounts"), dict) else {}
    raw_parties = facts.get("parties") if isinstance(facts.get("parties"), dict) else {}
    seller = raw_parties.get("seller") if isinstance(raw_parties.get("seller"), dict) else {}
    currency = first_nonempty(raw_amounts.get("currency"), facts.get("currency"), document.get("currency"))

    parties = facts.get("parties") if isinstance(facts.get("parties"), list) else []
    if not parties:
        if seller:
            parties.append(compact({"role": "seller", **seller}))
        elif facts.get("merchant"):
            parties.append({"role": "seller", "name": facts.get("merchant")})
        buyer = raw_parties.get("buyer") if isinstance(raw_parties.get("buyer"), dict) else None
        if buyer:
            parties.append(compact({"role": "buyer", **buyer}))

    amounts = facts.get("amounts") if isinstance(facts.get("amounts"), list) else []
    if not amounts:
        amounts = [
            amount_row("subtotal", raw_amounts.get("subtotal"), currency),
            amount_row("discount", raw_amounts.get("discount"), currency),
            amount_row("tax", first_nonempty(raw_amounts.get("tax"), raw_amounts.get("vat"), facts.get("vat")), currency, {"rate": first_nonempty(raw_amounts.get("taxRate"), raw_amounts.get("vatRate"))}),
            amount_row("service_charge", raw_amounts.get("serviceCharge"), currency, {"rate": raw_amounts.get("serviceChargeRate")}),
            amount_row("total", first_nonempty(raw_amounts.get("total"), facts.get("total")), currency),
            amount_row("paid", first_nonempty(raw_amounts.get("paid"), facts.get("cash")), currency),
            amount_row("change", first_nonempty(raw_amounts.get("change"), facts.get("change")), currency),
        ]

    identifiers = facts.get("identifiers") if isinstance(facts.get("identifiers"), list) else []
    if not identifiers:
        identifiers = [
            {"type": "document_number", "value": first_nonempty(document.get("documentNumber"), document.get("receiptNumber"), facts.get("invoiceNumber"))},
            {"type": "receipt_number", "value": document.get("receiptNumber")},
            {"type": "transaction_number", "value": document.get("transactionNumber")},
            {"type": "pos_id", "value": first_nonempty(document.get("posId"), facts.get("posId"))},
            {"type": "tax_id", "value": first_nonempty(seller.get("taxId"), facts.get("taxId"))},
            {"type": "booking_reference", "value": first_nonempty(facts.get("travelItinerary", {}).get("bookingReference") if isinstance(facts.get("travelItinerary"), dict) else None, facts.get("hotelBooking", {}).get("bookingReference") if isinstance(facts.get("hotelBooking"), dict) else None)},
            {"type": "serial_number", "value": facts.get("warranty", {}).get("serialNumber") if isinstance(facts.get("warranty"), dict) else None},
        ]
    identifiers = [item for item in (compact(identifiers) or []) if isinstance(item, dict) and item.get("value")]

    events = facts.get("events") if isinstance(facts.get("events"), list) else []
    if not events:
        issue_date = first_nonempty(document.get("issueDate"), facts.get("date"))
        if issue_date:
            events.append(compact({"type": "issued", "date": issue_date, "time": first_nonempty(document.get("issueTime"), facts.get("time"))}))

    items = facts.get("items") if isinstance(facts.get("items"), list) else []
    if not items:
        retail = facts.get("retailReceipt") if isinstance(facts.get("retailReceipt"), dict) else {}
        restaurant = facts.get("restaurantReceipt") if isinstance(facts.get("restaurantReceipt"), dict) else {}
        items.extend([{"type": "retail_line_item", **item} for item in retail.get("lineItems", []) if isinstance(item, dict)])
        items.extend([{"type": "restaurant_line_item", **item} for item in restaurant.get("lineItems", []) if isinstance(item, dict)])

    known = {
        "schemaVersion", "documentEnvelope", "document", "parties", "events", "amounts", "payments",
        "items", "identifiers", "observations", "typed", "merchant", "date", "time", "total",
        "currency", "paymentMethod", "cash", "change", "taxId", "invoiceNumber", "posId", "vat",
        "retailReceipt", "restaurantReceipt", "travelItinerary", "hotelBooking", "warranty",
        "utilityBill", "reconciliation", "unmappedFields",
    }
    observations = facts.get("observations") if isinstance(facts.get("observations"), list) else []
    for key, value in (facts.get("unmappedFields") or {}).items() if isinstance(facts.get("unmappedFields"), dict) else []:
        observations.append(compact({"key": key, "value": value, "source": "unmappedFields"}))
    for key, value in facts.items():
        if key in known or re.search(r"_page\d+_tile\d+$", key, flags=re.I):
            continue
        observations.append(compact({"key": key, "value": value, "source": "legacy_or_extractor_field"}))

    typed = facts.get("typed") if isinstance(facts.get("typed"), dict) else {}
    if facts.get("schemaVersion") == "receipt-v1" or facts.get("retailReceipt") or facts.get("restaurantReceipt"):
        typed.setdefault(
            "receipt",
            compact(
                {
                    "schemaVersion": "receipt-v1" if facts.get("schemaVersion") == "receipt-v1" else None,
                    "document": facts.get("document"),
                    "parties": facts.get("parties"),
                    "amounts": facts.get("amounts"),
                    "payments": facts.get("payments"),
                    "retailReceipt": facts.get("retailReceipt"),
                    "restaurantReceipt": facts.get("restaurantReceipt"),
                    "reconciliation": facts.get("reconciliation"),
                }
            ),
        )
    for key in ["travelItinerary", "travelItineraryDraft", "hotelBooking", "hotelBookingDraft", "warranty", "warrantyDraft", "utilityBill", "utilityBillDraft"]:
        if facts.get(key):
            typed.setdefault(key, facts[key])

    return compact(
        {
            "schemaVersion": "document-v1",
            "document": {
                "kind": normalize_document_kind(facts, text),
                "title": document.get("title"),
                "number": first_nonempty(document.get("number"), document.get("documentNumber"), document.get("receiptNumber"), facts.get("invoiceNumber")),
                "date": first_nonempty(document.get("issueDate"), facts.get("date")),
                "time": first_nonempty(document.get("issueTime"), facts.get("time")),
                "currency": currency,
                "language": document.get("language"),
                "sourceSchemaVersion": facts.get("schemaVersion"),
            },
            "parties": parties,
            "events": events,
            "amounts": [item for item in amounts if item],
            "payments": facts.get("payments") if isinstance(facts.get("payments"), list) else [],
            "items": items,
            "identifiers": identifiers,
            "observations": observations,
            "typed": typed,
        }
    )


def normalize_document_facts(facts: Dict[str, Any], text: str) -> Dict[str, Any]:
    if not isinstance(facts, dict):
        return {}
    normalized = dict(facts)
    mode = normalize_text(str(normalized.get("evidenceMode") or normalized.get("evidence_mode") or "")).lower().replace("-", "_").replace(" ", "_")
    has_formal_signals = bool(
        normalized.get("documentEnvelope")
        or normalized.get("document")
        or normalized.get("schemaVersion") in ("document-v1", "receipt-v1")
        or normalized.get("retailReceipt")
        or normalized.get("restaurantReceipt")
        or normalized.get("travelItinerary")
        or normalized.get("travelItineraryDraft")
        or normalized.get("hotelBooking")
        or normalized.get("hotelBookingDraft")
        or normalized.get("utilityBill")
        or normalized.get("utilityBillDraft")
    )
    if mode in ("fact_spec", "unknown_observation") and not has_formal_signals:
        return normalized
    normalized["documentEnvelope"] = build_document_envelope(normalized, text)
    return normalized


def enrich_record(
    vault_dir: Path,
    record_id: Optional[str],
    query: Optional[str],
    extracted_text: Optional[str],
    extracted_facts: List[str],
    facts_json: Optional[str],
    confidence: str,
    extractor: str,
    evidence_path: Optional[str] = None,
    evidence_sha: Optional[str] = None,
    model_invocation_id: Optional[str] = None,
    usage_json: Optional[str] = None,
    provider_json: Optional[str] = None,
    summary: Optional[str] = None,
    summary_source: Optional[str] = None,
    document_kind_suggestion: Optional[str] = None,
    replace_existing: bool = False,
) -> Dict[str, Any]:
    record_id, path = resolve_record_path(vault_dir, record_id, query)
    record = load_record(path)
    timestamp = now_iso()
    loaded_facts = load_json_arg(facts_json, "--facts-json") if facts_json else None
    facts = loaded_facts or {}
    facts.update(parse_fact_patches(extracted_facts))
    text = normalize_text(extracted_text or "")
    facts = normalize_document_facts(facts, text)
    if not text and not facts:
        raise ValueError("Provide --text or at least one --fact for enrichment")
    evidence = find_evidence(record, evidence_path, evidence_sha)
    if (evidence_path or evidence_sha) and not evidence:
        raise ValueError("No matching evidence found for enrichment")
    enrichment_id = f"enr_{timestamp.replace('-', '').replace(':', '').replace('Z', 'Z')}_{uuid.uuid4().hex[:8]}"
    enrichment = {
        "id": enrichment_id,
        "type": "evidence_extraction",
        "status": "active",
        "createdAt": timestamp,
        "extractor": {"name": normalize_text(extractor)},
        "confidence": confidence,
        "sourceEvidence": None
        if not evidence
        else {
            "path": evidence.get("path"),
            "originalPath": evidence.get("originalPath"),
            "sha256": evidence.get("sha256"),
            "type": evidence.get("type"),
        },
        "extractedText": text,
        "extractedFacts": facts,
    }
    summary_text = normalize_text(summary or "")
    if summary_text:
        enrichment["summary"] = summary_text
        enrichment["displaySummary"] = summary_text
        source = normalize_text(summary_source or "")
        enrichment["summarySource"] = source if source else "unknown"
    kind_suggestion = normalize_text(document_kind_suggestion or "")
    if kind_suggestion:
        enrichment["documentKindSuggestion"] = kind_suggestion
    if model_invocation_id:
        enrichment["modelInvocationId"] = normalize_text(model_invocation_id)
    usage = load_json_arg(usage_json, "--usage-json")
    if usage is not None:
        enrichment["usage"] = usage
    provider = load_json_arg(provider_json, "--provider-json")
    if provider is not None:
        enrichment["provider"] = provider

    superseded_ids: List[str] = []
    changes: List[Dict[str, Any]] = []
    if replace_existing:
        for existing in record.setdefault("enrichments", []):
            if not replacement_candidate_matches(existing, enrichment):
                continue
            old_status = existing.get("status", "active")
            existing["status"] = "superseded"
            existing["supersededBy"] = enrichment_id
            existing["supersededAt"] = timestamp
            superseded_ids.append(existing.get("id", ""))
            changes.append(
                {
                    "field": f"enrichments.{existing.get('id')}.status",
                    "old": old_status,
                    "new": "superseded",
                }
            )
    if superseded_ids:
        enrichment["replaces"] = [item for item in superseded_ids if item]

    if evidence and extractor == "current-agent":
        evidence.pop("recognition", None)
    record.setdefault("enrichments", []).append(enrichment)
    record["tags"] = tags_for_record(record)
    changes.append(
        {
            "field": "enrichments",
            "old": None,
            "new": {"id": enrichment_id, "extractor": enrichment["extractor"], "confidence": confidence},
        }
    )
    record.setdefault("history", []).append(
        {
            "at": timestamp,
            "changes": changes,
        }
    )
    record["updatedAt"] = timestamp
    write_record(vault_dir, record)
    index_record(vault_dir, record, path)
    return record


def print_output(payload: Any, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return
    if isinstance(payload, list):
        for item in payload:
            facts = item.get("facts", {})
            summary = facts.get("raw_text", item.get("title", ""))
            print(f"{item['id']} | {item['title']} | {item['category']} | {summary}")
        return
    if isinstance(payload, dict) and "id" in payload:
        print(f"{payload['id']} | {payload['title']} | {payload['category']}")
        print(json.dumps(payload.get("facts", {}), ensure_ascii=False, sort_keys=True))
        return
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Life Vault MVP CLI")
    parser.add_argument("--vault-dir", default="vault", help="Vault directory")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize vault storage")

    alias_add = sub.add_parser("alias-add", help="Add a user capture alias")
    alias_add.add_argument("--text", required=True)
    alias_add.add_argument("--locale", default="en")
    alias_add.add_argument("--intent", default="life_vault.capture")

    sub.add_parser("alias-list", help="List configured aliases")

    alias_test = sub.add_parser("alias-test", help="Test alias matching")
    alias_test.add_argument("--text", required=True)

    capture_cmd = sub.add_parser("capture", help="Capture a fact")
    capture_cmd.add_argument("--text", required=True)
    capture_cmd.add_argument("--title")
    capture_cmd.add_argument("--locale")
    capture_cmd.add_argument("--message-id")
    capture_cmd.add_argument("--confidence", default="medium", choices=["high", "medium", "low"])
    capture_cmd.add_argument("--evidence", action="append", default=[])
    capture_cmd.add_argument("--access-scope")

    search_cmd = sub.add_parser("search", help="Search records")
    search_cmd.add_argument("--query", required=True)
    search_cmd.add_argument("--limit", type=int, default=5)

    update_cmd = sub.add_parser("update", help="Patch title or facts on an existing record")
    update_cmd.add_argument("--record-id")
    update_cmd.add_argument("--query")
    update_cmd.add_argument("--title")
    update_cmd.add_argument("--fact", action="append", default=[])

    attach_cmd = sub.add_parser("attach-evidence", help="Attach evidence files to an existing record")
    attach_cmd.add_argument("--record-id")
    attach_cmd.add_argument("--query")
    attach_cmd.add_argument("--evidence", action="append", default=[])

    summary_cmd = sub.add_parser("enrichment-summary-set", help="Set a summary on an existing enrichment")
    summary_cmd.add_argument("--record-id")
    summary_cmd.add_argument("--query")
    summary_cmd.add_argument("--enrichment-id")
    summary_cmd.add_argument("--summary", required=True)

    enrich_cmd = sub.add_parser("enrich", help="Attach extracted evidence content to a record")
    enrich_cmd.add_argument("--record-id")
    enrich_cmd.add_argument("--query")
    enrich_cmd.add_argument("--evidence-path")
    enrich_cmd.add_argument("--evidence-sha")
    enrich_cmd.add_argument("--extractor", default="external")
    enrich_cmd.add_argument("--confidence", default="medium", choices=["high", "medium", "low"])
    enrich_cmd.add_argument("--text")
    enrich_cmd.add_argument("--fact", action="append", default=[])
    enrich_cmd.add_argument("--facts-json")
    enrich_cmd.add_argument("--model-invocation-id")
    enrich_cmd.add_argument("--usage-json")
    enrich_cmd.add_argument("--provider-json")
    enrich_cmd.add_argument("--summary")
    enrich_cmd.add_argument("--summary-source")
    enrich_cmd.add_argument("--document-kind-suggestion")
    enrich_cmd.add_argument(
        "--replace-existing",
        action="store_true",
        help="Mark matching active enrichments for the same evidence/schema as superseded",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    vault_dir = Path(args.vault_dir).expanduser()
    with writer_lock(vault_dir):
        return execute(args, vault_dir)


def execute(args, vault_dir):
    try:
        if args.command == "init":
            ensure_vault(vault_dir)
            print_output({"status": "ok", "vaultDir": str(vault_dir)}, args.json)
        elif args.command == "alias-add":
            print_output(add_alias(vault_dir, args.text, args.locale, args.intent), args.json)
        elif args.command == "alias-list":
            ensure_vault(vault_dir)
            print_output(list(iter_aliases(load_config(vault_dir))), args.json)
        elif args.command == "alias-test":
            ensure_vault(vault_dir)
            matched = match_alias(args.text, load_config(vault_dir))
            payload = None if not matched else {"alias": matched[0], "body": matched[1]}
            print_output(payload or {"match": None}, args.json)
        elif args.command == "capture":
            print_output(
                capture(
                    vault_dir,
                    args.text,
                    title=args.title,
                    locale=args.locale,
                    message_id=args.message_id,
                    confidence=args.confidence,
                    evidence_paths=args.evidence,
                    access_scope=args.access_scope,
                ),
                args.json,
            )
        elif args.command == "search":
            print_output(search(vault_dir, args.query, args.limit), args.json)
        elif args.command == "update":
            print_output(update_record(vault_dir, args.record_id, args.query, args.fact, title=args.title), args.json)
        elif args.command == "attach-evidence":
            print_output(attach_evidence(vault_dir, args.record_id, args.query, args.evidence), args.json)
        elif args.command == "enrichment-summary-set":
            print_output(
                update_enrichment_summary(
                    vault_dir,
                    args.record_id,
                    args.query,
                    args.enrichment_id,
                    args.summary,
                ),
                args.json,
            )
        elif args.command == "enrich":
            print_output(
                enrich_record(
                    vault_dir,
                    args.record_id,
                    args.query,
                    extracted_text=args.text,
                    extracted_facts=args.fact,
                    facts_json=args.facts_json,
                    confidence=args.confidence,
                    extractor=args.extractor,
                    evidence_path=args.evidence_path,
                    evidence_sha=args.evidence_sha,
                    model_invocation_id=args.model_invocation_id,
                    usage_json=args.usage_json,
                    provider_json=args.provider_json,
                    summary=args.summary,
                    summary_source=args.summary_source,
                    document_kind_suggestion=args.document_kind_suggestion,
                    replace_existing=args.replace_existing,
                ),
                args.json,
            )
        else:
            raise ValueError(f"Unsupported command: {args.command}")
    except Exception as exc:
        print(f"life-vault error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
