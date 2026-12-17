#!/usr/bin/env python3
"""Private, single-tenant Agent intake. No network, model resolver or shell."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import time

import life_vault as lv


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(262144), b""):
            h.update(block)
    return h.hexdigest()


def intake(root, args, payload=None):
    cfg = lv.load_config(root)["enrichmentPolicy"]
    mode = cfg.get("owner", "agent")
    sha = digest(args.evidence) if args.evidence else args.sha
    if not sha or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError("Supply evidence or a SHA-256")
    records = root / "records"
    hits = []
    for file in records.glob("*.json"):
        r = lv.load_record(file)
        if r.get("validity", {}).get("archived") or r.get("accessScope") != "private-only":
            continue
        if args.record_id and args.record_id != r["id"]:
            continue
        for item in r.get("evidence", []):
            if item.get("sha256") == sha:
                hits.append((r, item))
                break
    if len(hits) > 1:
        return {"status": "ambiguous", "recordIds": [r["id"] for r, _ in hits]}
    if not hits:
        if args.action != "begin" or not args.evidence or args.record_id or not args.text:
            raise ValueError("No matching private evidence")
        r = lv.capture(root, args.text, message_id=args.message_id,
                       evidence_paths=[str(args.evidence.resolve())], access_scope="private-only")
        item = r["evidence"][0]
    else:
        r, item = hits[0]
    asset = Path(item["path"]).resolve()
    if item["sha256"] != sha or asset.parent != (root / "assets" / r["id"]).resolve() or digest(asset) != sha:
        raise ValueError("Evidence integrity check failed; do not report saved")
    key = r["id"]
    base = dict(recordId=key, sha=sha, originalSaved=True, owner=mode, replyOwner="agent")
    current = [e for e in lv.active_enrichments(r)
               if (e.get("sourceEvidence") or {}).get("sha256") == sha]
    if current:
        return {**base, "status": "stored", "reuse": True,
                "fields": [e.get("extractedFacts", {}) for e in current],
                "summaries": [e.get("summary", "") for e in current]}
    if mode == "background" and cfg.get("autoEnrich") is not True:
        mode = "disabled"
    if mode != "agent":
        return {**base, "status": "background" if mode == "background" else "original_only",
                "replyOwner": "hook" if mode == "background" else "agent"}
    if asset.stat().st_size > cfg["maxEvidenceBytes"]:
        return {**base, "status": "original_only", "reason": "size_budget"}
    state = item.get("recognition", {})
    live = state.get("until", 0) > time.time()
    if args.action == "status" or (args.action == "begin" and live):
        return {**base, "status": "in_progress" if live else "original_only",
                "reason": state.get("reason", "unprocessed") if not live else "claimed"}
    if args.action == "begin":
        token = secrets.token_hex(16)
        item["recognition"] = dict(tokenHash=hashlib.sha256(token.encode()).hexdigest(),
                                   until=int(time.time()) + 600)
        lv.write_record(root, r)
        return {**base, "status": "needs_agent", "token": token, "path": str(asset),
                "route": "current_session_only", "maxPages": cfg["autoEnrichPdfMaxPages"],
                "maxChars": cfg["llmInputMaxChars"]}
    if not live or not secrets.compare_digest(state["tokenHash"], hashlib.sha256(args.token.encode()).hexdigest()):
        raise ValueError("Not the current owner; check status")
    if args.action == "defer":
        item["recognition"] = {"reason": args.reason}
        lv.write_record(root, r)
        return {**base, "status": "original_only", "reason": args.reason}
    facts = payload.get("facts", {})
    text = payload.get("text", "")
    summary = payload.get("summary", "")
    if not isinstance(facts, dict) or not isinstance(text, str) or not isinstance(summary, str):
        raise ValueError("Invalid extraction types")
    if not text.strip() and not any(str(k).strip() and v not in ("", None, [], {}) for k, v in facts.items()):
        raise ValueError("No verified fields or readable text; use defer")
    if len(json.dumps(payload, ensure_ascii=False)) > cfg["llmInputMaxChars"]:
        raise ValueError("Extraction exceeds budget")
    # An unknown type is not a receipt. Do not manufacture an envelope for plain facts.
    if not any(k in facts for k in ("document", "documentEnvelope", "schemaVersion", "evidenceMode")):
        facts["evidenceMode"] = "unknown_observation"
    saved = lv.enrich_record(root, key, None, text, [], json.dumps(facts), "medium",
                             "current-agent", evidence_sha=sha, summary=summary, summary_source="agent")
    check = lv.load_record(records / (key + ".json"))
    last = lv.active_enrichments(check)[-1]
    if (last["id"] != saved["enrichments"][-1]["id"] or last["sourceEvidence"]["sha256"] != sha
            or not all(last["extractedFacts"].get(k) == v for k, v in facts.items())):
        raise ValueError("Readback mismatch; verify before reporting")
    return {**base, "status": "stored", "reuse": False, "fields": [last["extractedFacts"]],
            "summaries": [last.get("summary", "")]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["begin", "status", "commit", "defer"])
    parser.add_argument("--vault-dir", type=Path, default=Path("vault"))
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--text")
    parser.add_argument("--message-id")
    parser.add_argument("--record-id")
    parser.add_argument("--sha")
    parser.add_argument("--token", default="")
    parser.add_argument("--reason", choices=["no_vision", "unreadable", "budget", "interrupted"],
                        default="no_vision")
    args = parser.parse_args()
    payload = json.load(sys.stdin) if args.action == "commit" else None
    root = args.vault_dir.expanduser().resolve()
    with lv.writer_lock(root):
        lv.ensure_vault(root)
        result = intake(root, args, payload)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"intake: {exc}")
