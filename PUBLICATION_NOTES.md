# Life Vault 0.7.0-rc1

Host-neutral prerelease for evaluation. Not a stable release.

- New agent-owned intake, original-file integrity checks, ten-minute claims,
  duplicate reuse, explicit deferral, and structured readback.
- Prompt-first evidence attachment retains the original note ID.
- No background provider lookup, API keys, platform hooks, private records,
  deployment settings or real user fixtures are bundled.
- Use the core CLI and the agent helper with the same absolute vault path.
  Existing records need no bulk rewrite. Back up the vault before testing.
- A host that previously ran auto-enrichment must turn off concurrent readers
  and their independent notifications before switching to agent mode.
- Synthetic tests exercise the package, not model accuracy or live chat delivery.
  Validate those separately with a non-sensitive attachment before production.

Run from the repository root:

```bash
python3 skills/life-vault/scripts/test_life_vault.py
python3 skills/life-vault/scripts/test_intake.py
```
