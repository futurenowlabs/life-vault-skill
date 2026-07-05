---
name: "life-vault"
description: "Life Vault v0.6.4-rc1: evidence-backed facts with summaries."
---

# Life Vault

Use Life Vault as a private, evidence-first personal fact store. It is for facts the user may need later, not for agent personality memory, TODO state, or reminders.

## Boundary

- Save household specs, purchases, receipts, warranties, devices, materials, serials, photos, PDFs, screenshots, and source links here.
- Do not store behavior-changing user preferences here. Route those to long-term memory.
- Do not store future actions here. Route those to task or reminder systems.
- Default records to `private-only` unless user or host policy explicitly narrows or broadens scope.
- Preserve original evidence when supplied; summaries alone are not enough.

## Facts-First Enrichment

Life Vault is facts-first, not schema-first. The first durable goal is to preserve useful facts, evidence, extracted text, and searchable tags with minimal assumptions.

Default flow:

1. preserve original evidence
2. extract readable text and basic fields
3. store useful stable fields in `facts` and active `enrichments[].extractedFacts`
4. index values into tags/search
5. add typed structures only when the document family and field semantics are stable enough

Do not require the system to choose a final schema before storing or answering. Any image or document without a mature typed parser should still become useful through `facts`, `tags`, active enrichments, extracted text, and evidence.

Typed structures such as `documentEnvelope`, `receipt-v1`, `travelItineraryDraft`, provider parsers, or optional object/product views are compatible overlays. They are not replacements for the flexible fact base.

When designing or reviewing parsers for travel, credentials, receipts, or tickets, check for overdesign. If a typed structure mostly mirrors fields that already work well as facts, tags, and extracted text, keep it optional until repeated samples prove the stronger shape is worth the complexity.

## Handling Modes

Use three handling modes:

- `fact/spec`: object, product, home, pet, hardware, device, and material specifications. Keep stable fields in `facts`; preserve model output in `enrichments[].extractedFacts`; preserve readable text; index useful values as tags. This mode should stay intentionally loose.
- `document/credential`: receipts, invoices, travel itineraries, hotel bookings, warranties, bills, confirmations, statements, and similar formal documents. These may use `documentEnvelope`, `receipt-v1`, and typed drafts.
- `unknown/observation`: low-confidence evidence or first-seen material that should remain searchable without pretending to have a stable schema.

Choose `fact/spec` when evidence is primarily a photographed object, package label, device plate, shelf tag, product spec, or user-supplied household fact. Choose `document/credential` when evidence is primarily a transactional or official document with parties, dates/events, identifiers, amounts, obligations, reservations, or validity.

## Search And Answer Routing

Users should not need a special retrieval command. Natural personal-history queries about saved receipts, tickets, bookings, warranties, household specs, device details, purchases, or source documents should be treated as Life Vault retrieval candidates.

Answering order:

1. run Life Vault search with the natural query
2. inspect active enrichments for the best records
3. answer from the matching storage shape
4. use active `extractedText` as fallback when structured fields are missing
5. show the top 1-3 candidates when several records are plausible

For fact/spec records, read `facts`, active `enrichments[].extractedFacts`, `extractedText`, and tags before consulting any formal document structure.

For formal documents, inspect `documentEnvelope`, typed drafts, or `receipt-v1` before falling back to extracted text.

Direct private chats may answer from private records when the requester is authorized. Group chats and shared surfaces require requester/scope checks before returning private content.

## Quick Start

Initialize a vault:

```bash
python3 skills/life-vault/scripts/life_vault.py init
```

Add a capture alias:

```bash
python3 skills/life-vault/scripts/life_vault.py alias-add --text "remember" --locale en
```

Capture a fact:

```bash
python3 skills/life-vault/scripts/life_vault.py capture \
  --text "remember Kitchen bulb socket E27 warm white 2700K"
```

Capture a fact with evidence:

```bash
python3 skills/life-vault/scripts/life_vault.py capture \
  --text "remember Example Store receipt" \
  --evidence /path/to/photo.jpg
```

Search facts:

```bash
python3 skills/life-vault/scripts/life_vault.py search --query "kitchen bulb E27"
```

Correct a record:

```bash
python3 skills/life-vault/scripts/life_vault.py update \
  --query "kitchen bulb" \
  --fact socket=GU10
```

Attach extracted evidence content to an existing record:

```bash
python3 skills/life-vault/scripts/life_vault.py enrich \
  --query "Example Store receipt" \
  --evidence-path /path/to/photo.jpg \
  --extractor "host-vision-adapter" \
  --text "Example Store tax invoice total 123.45 USD" \
  --summary "Example Store tax invoice total 123.45 USD." \
  --summary-source model \
  --document-kind-suggestion tax_invoice \
  --fact merchant="Example Store" \
  --fact total="123.45 USD"
```

## Host Adapter Contract

The skill core owns durable write-back, provenance, correction history, and indexing. It does not call OCR, vision, LLMs, chat APIs, or PDF renderers directly.

Host adapters should:

1. select a record and evidence file
2. run OCR/vision through the host's model governance layer
3. record usage and attribution in the host's ledger when required
4. call `life_vault.py enrich` with extracted text, structured facts, confidence, source evidence, and optional invocation metadata

Host extractors may pass a model-produced `--summary`, `--summary-source`, and `--document-kind-suggestion` into `life_vault.py enrich`. When the summary comes from the same model extraction call, use `summarySource = model`; deterministic summaries should remain fallback or mature-parser renderers. The summary is for user-facing scan/egress surfaces, while retrieval and answers should still prefer structured facts and active extracted text.

Extractor commands or host adapters may return skipped outcomes for unsupported or over-budget evidence. Skipped extraction should leave captured evidence available for manual scoped processing instead of writing empty active enrichments.

Read `references/schema.md` when changing the schema or adding ingestion surfaces. Read `references/host-adapters.md` when wiring Life Vault into a chat, OCR, vision, PDF, or local-rule host.

## Script Guide

- `scripts/life_vault.py`
  - `init`: create directories, config, and SQLite index
  - `alias-add`, `alias-list`, `alias-test`: manage multilingual prefix aliases
  - `capture`: create an evidence-first fact record
  - `search`: query by FTS and fallback substring matching
  - `update`: patch titles/facts and preserve correction history
  - `enrichment-summary-set`: patch an active enrichment summary without re-running extraction
  - `enrich`: attach externally extracted evidence text/facts/summaries without invoking models
- `scripts/test_life_vault.py`
  - runs synthetic smoke/regression tests with a temporary vault

## Operating Notes

- Prefer `--json` when another script or router consumes output.
- Copy evidence into `assets/<record-id>/` so records can outlive chat attachments.
- Keep model/OCR calls outside the skill core.
- Use `--replace-existing` when an improved extractor, prompt, renderer, or schema intentionally reprocesses the same evidence.
- Superseded enrichments remain in record history; default search and answers should use active enrichments.
- Do not expose private records in shared surfaces without requester and scope checks in the host adapter.
