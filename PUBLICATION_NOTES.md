# Life Vault 0.7.0-rc1

Host-neutral prerelease for evaluation. Not a stable release.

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

## Changes and upgrade notes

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

## Maintainer release check

Keep the installation block in `skills/life-vault/SKILL.md` canonical. When changing
dependencies, supported hosts, ref or test commands, update it and the offline probe
together. Review new imports, external executables, dynamic imports and optional
capabilities. The static import check cannot detect every external requirement.
Run from the repository root and commit the synchronized files together:

```sh
python3 skills/life-vault/scripts/check_install.py --sync-docs
python3 skills/life-vault/scripts/check_install.py
python3 skills/life-vault/scripts/test_life_vault.py
python3 skills/life-vault/scripts/test_intake.py
```
