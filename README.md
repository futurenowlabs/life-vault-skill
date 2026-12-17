# Life Vault Skill

Life Vault is a private, facts-first vault for evidence-backed personal records. It is designed for agents that need to preserve useful details from user text, photos, PDFs, screenshots, labels, receipts, tickets, warranties, and other evidence without forcing every capture into a heavy schema.

## 0.7.0-rc1 - Agent-first attachment intake

Ask your agent: "Install and verify Life Vault using the instructions at
https://github.com/futurenowlabs/life-vault-skill/tree/pre/v0.7.0-rc1/skills/life-vault."

<!-- life-vault-install:start -->
## Install and verify with your agent

For this preview, use repository `futurenowlabs/life-vault-skill`, ref
`pre/v0.7.0-rc1`, path `skills/life-vault`. Do not substitute the default branch.
If your installer cannot parse a branch containing a slash, supply ref and path separately.

1. After the user requests installation, use the host's supported skill installer.
   Install the **whole directory**, including `SKILL.md`, `scripts/` and `references/`.
   Check the host can run Python and use persistent private storage. If it can only
   read the repository, say so; reading instructions is not installation.
2. **Required:** Python 3.9+ with SQLite FTS5; standard library only.
   No separate API key or background service is needed. Image and PDF understanding
   depend on the host's authorized capabilities. Without them, preserve the original
   and say what could not be read. Never switch providers to complete installation.
3. From the installed directory run the offline checks below. Stop on failure,
   report the missing capability and ask before changing system dependencies.

```sh
python3 scripts/check_install.py
python3 scripts/test_life_vault.py
python3 scripts/test_intake.py
```

4. Use an existing private vault or initialize a persistent user-only directory
   **outside** the skill and repository. Set `SKILL` to the installed directory and
   `VAULT` to that user's absolute vault path. Keep the same path across sessions.
   On upgrade, back up existing data and disable duplicate readers before switching.
   For a new vault run `python3 "$SKILL/scripts/life_vault.py" --vault-dir "$VAULT" init`.
5. Report the installed version, location, vault path, checks, available attachment
   capabilities and whether the host needs a reload or a new session. Do not claim
   end-to-end success until a non-sensitive sample can be found in a fresh session.
<!-- life-vault-install:end -->

## Save an attachment

From the repository root, with VAULT and FILE set to absolute paths:

```bash
python3 skills/life-vault/scripts/intake.py begin --vault-dir "$VAULT" --evidence "$FILE" --text "Product label"
```

Only a needs_agent response gives the caller a temporary claim. Use the current
session to read the attachment; do not start another model job. Follow SKILL.md to
commit verified fields or defer when vision is unavailable. The helper preserves
originals, checks hashes and coordinates claims; it does not perform OCR or select
providers. Reuse stored evidence instead of reading it twice.

## What This Package Contains

- `skills/life-vault/SKILL.md`: reusable agent instructions
- `skills/life-vault/scripts/life_vault.py`: standard-library CLI helper for capture, evidence storage, enrichment write-back, search, and correction history
- `skills/life-vault/scripts/test_life_vault.py`: synthetic smoke/regression tests
- `skills/life-vault/references/schema.md`: storage and adapter contract
- `skills/life-vault/references/host-adapters.md`: optional integration notes for chat hooks, OCR, vision, PDF extraction, and local rule systems

## Core Principle

Life Vault is facts-first, not schema-first.

The durable base is:

- original evidence
- readable extracted text
- stable `facts`
- searchable `tags`
- active `enrichments[].extractedFacts`

Typed structures such as document envelopes, receipt schemas, itinerary drafts, provider parsers, or object/product views are optional derived surfaces. Add them only when they improve retrieval, answer quality, or repeated workflow reliability.

## Quick Start

```bash
python3 skills/life-vault/scripts/life_vault.py --vault-dir "$VAULT" init
python3 skills/life-vault/scripts/life_vault.py --vault-dir "$VAULT" alias-add --text "remember" --locale en
python3 skills/life-vault/scripts/life_vault.py --vault-dir "$VAULT" capture --text "remember Kitchen bulb socket E27 warm white 2700K"
python3 skills/life-vault/scripts/life_vault.py --vault-dir "$VAULT" search --query "E27 kitchen bulb"
```

Attach externally extracted OCR or vision output:

```bash
python3 skills/life-vault/scripts/life_vault.py --vault-dir "$VAULT" enrich \
  --query "Kitchen bulb" \
  --extractor "example-vision-adapter" \
  --text "Example LED bulb E27 9 W 2700 K" \
  --summary "Example LED bulb: E27, 9 W, 2700 K." \
  --summary-source model \
  --document-kind-suggestion product_label \
  --fact socket=E27 \
  --fact power="9 W" \
  --fact colorTemperature="2700 K"
```

## Optional Host Adapters

Life Vault core has no OCR, vision, LLM, Telegram, Discord, Feishu/Lark, or PDF-rendering dependency. A minimal host only needs Python's standard library to capture text facts, preserve evidence files, search, and update records.

Hosts may add optional adapters for richer workflows:

- decide when a user message is an explicit Life Vault capture
- download or resolve platform attachments into local file paths, then copy supported evidence into the vault through the CLI
- run OCR/vision/model extraction through the host's own governance layer
- call `life_vault.py enrich` with extracted text, structured facts, confidence, and provenance
- enforce privacy and requester-scope checks before answering from private records

For chat clients, "file upload support" means the host adapter can turn platform-specific attachment handles into local files. Telegram `file_id`, Discord attachment URLs, Feishu/Lark file tokens, web uploads, and CLI file paths all need adapter-specific download/auth logic before they reach Life Vault core.

Vision, OCR, and LLM support is also host-owned. Life Vault core does not choose a model, hold API keys, send image/PDF requests, write token ledgers, or define provider-specific prompts. A host may use any model provider or local OCR stack, then write the extracted result back through `life_vault.py enrich`.

Optional host extractors can also write a user-facing enrichment summary through `--summary`, `--summary-source`, and `--document-kind-suggestion`. Model summaries are display metadata for egress and quick scanning; structured facts and active extracted text remain the retrieval source of truth.

## What Is Not Included

This public package intentionally does not include private/workspace-specific provider parsers, local-rule databases, local-rule promotion engines, chat intake hooks, OCR/vision runners, or PDF render adapters.

The CLI includes only generic helper logic:

- lightweight fact extraction for common specs such as sockets, power, color, and prices
- evidence copying and provenance
- active enrichment write-back
- search indexing
- a generic `documentEnvelope` normalizer for extractor-provided formal document facts
- superseded enrichment history for reprocessing

Provider-specific parsers and local rules should live in host adapters or private deployments until they are proven portable and safe to publish with synthetic fixtures.

## Public Safety Notes

This public bundle uses synthetic examples only. It intentionally excludes private records, local memory files, chat hooks, host-specific runners, real receipt/ticket fixtures, cache files, and workspace-specific configuration.

## License

Apache-2.0. See `LICENSE`.
