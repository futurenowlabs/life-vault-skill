"""Offline preflight. Does not install packages, contact providers or open user data."""
import argparse
import ast
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 9)
REQUIREMENTS = "Python {}.{}+ with SQLite FTS5; standard library only.".format(*MIN_PYTHON)
START = "<!-- life-vault-install:start -->"
END = "<!-- life-vault-install:end -->"


def check(sync=False):
    if sys.version_info < MIN_PYTHON:
        raise SystemExit("Requires " + REQUIREMENTS)
    try:
        import sqlite3
        db = sqlite3.connect(":memory:")
        db.execute("CREATE VIRTUAL TABLE check_fts USING fts5(content)")
        db.close()
    except Exception as exc:
        raise SystemExit("SQLite FTS5 unavailable: " + str(exc))
    for name in ("SKILL.md", "scripts/intake.py", "scripts/life_vault.py",
                 "scripts/test_intake.py", "scripts/test_life_vault.py",
                 "references/schema.md", "references/extraction.md",
                 "references/open-type-discovery-and-projection.md", "references/host-adapters.md"):
        if not (ROOT / name).is_file():
            raise SystemExit("Incomplete installation: missing " + name)
    # Review new imports even if a package happens to be installed on this host.
    allowed = set(("__future__ argparse ast concurrent contextlib datetime hashlib json os "
                   "pathlib re secrets shutil sqlite3 subprocess sys tempfile time typing "
                   "unicodedata uuid life_vault check_install").split())
    used = set()
    for file in (ROOT / "scripts").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"), filename=str(file))):
            if isinstance(node, ast.Import):
                used.update(x.name.split(".")[0] for x in node.names)
            if isinstance(node, ast.ImportFrom):
                used.add((node.module or "").split(".")[0])
    if used - allowed:
        raise SystemExit("Review imports and update preflight + install notes: " + str(sorted(used - allowed)))
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    if skill.count(START) != 1 or skill.count(END) != 1:
        raise SystemExit("Missing installation instructions")
    block = skill.split(START)[1].split(END)[0]
    if REQUIREMENTS not in block:
        raise SystemExit("Update SKILL.md requirements: " + REQUIREMENTS)
    repo = ROOT.parent.parent
    # A standalone skill must not rely on repository files or modify host documents.
    if sync or (ROOT.parent.name == "skills" and (repo / "README.md").is_file()
                and (repo / "README.md").read_text(encoding="utf-8").startswith("# Life Vault Skill")):
        for name in ("README.md", "PUBLICATION_NOTES.md"):
            path = repo / name
            old = path.read_text(encoding="utf-8")
            if old.count(START) != 1 or old.count(END) != 1:
                raise SystemExit("Missing install markers in " + name)
            new = old.split(START)[0] + START + block + END + old.split(END)[1]
            if new != old:
                if not sync:
                    raise SystemExit(name + " is stale; run check_install.py --sync-docs")
                path.write_text(new, encoding="utf-8")
    print("PASS: Python " + sys.version.split()[0] + ", SQLite FTS5, package files, import policy, installation instructions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync-docs", action="store_true", help="Maintainer only: sync installation blocks in the source checkout")
    check(parser.parse_args().sync_docs)
