# Publication Notes

Prepared local public bundle for `life-vault` v0.6.4-rc1 evidence-backed facts with summaries.

## Included

- Apache-2.0 license
- Core skill instructions
- Standard-library CLI helper
- Public schema/reference docs
- Synthetic tests
- Host adapter contract
- Enrichment summary fields: `summary`, `displaySummary`, `summarySource`, and `documentKindSuggestion`
- CLI support for title updates and enrichment summary patching

## Excluded

- Private vault records and evidence
- Workspace memory files
- Chat-specific hooks
- Host-specific model/OCR/PDF runner scripts
- Workspace-specific provider parsers and local-rule runtime/data
- Real receipt, ticket, hotel, or travel validation fixtures
- `__pycache__` and other generated cache files
- Any GitHub remote or pushed repository state

## Before Public Push

- Decide whether the repository should include OpenClaw-specific installation instructions or stay host-neutral.
- Run the validation commands from this directory:

```bash
python3 skills/life-vault/scripts/test_life_vault.py
python3 /path/to/quick_validate.py skills/life-vault
```

This directory is a prepared local package only. It has not been pushed or published.

## v0.6.4-rc1 Hold

Do not push until the workspace integration tests and final live Life Vault smoke tests are green. The public package remains host-neutral and intentionally excludes OpenClaw Telegram hook code, private records, and local vision/PDF runner implementations.
