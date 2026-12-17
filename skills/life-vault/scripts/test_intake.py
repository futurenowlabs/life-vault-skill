"""Run from an unpacked skill with Python 3.9+, no host or network."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

S = Path(__file__).resolve().parent


def call(*args, data=None, fail=False, script="intake.py"):
    r = subprocess.run([sys.executable, S / script, "--vault-dir", root, *args],
                       input=json.dumps(data), capture_output=True, text=True)
    if fail:
        assert r.returncode != 0
        return
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def begin(_):
    return call("begin", "--text", "remember Property record", "--evidence", photo, "--message-id", "fixture:1")


with TemporaryDirectory() as tmp:
    root = Path(tmp) / "vault"
    photo = Path(tmp) / "sample.pdf"
    photo.write_bytes(b"%PDF-mock")
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        replies = list(pool.map(begin, range(3)))
    assert sorted(x["status"] for x in replies) == ["in_progress", "in_progress", "needs_agent"]
    a = next(x for x in replies if x["status"] == "needs_agent")
    assert a["route"] == "current_session_only"
    assert len(list((root / "records").glob("*.json"))) == 1
    # The hook arriving second must not create another record.
    hook = call("--json", "capture", "--text", "Property record", "--message-id", "fixture:1",
                "--evidence", photo, script="life_vault.py")
    assert hook["id"] == a["recordId"]
    ref = ["--record-id", a["recordId"], "--sha", a["sha"]]
    token = ["--token", a["token"]]
    call("commit", *ref, *token, data={"summary": "only"}, fail=True)
    call("commit", *ref, "--token", "bad", data={"text": "bad"}, fail=True)
    assert call("defer", *ref, *token)["status"] == "original_only"
    assert call("status", *ref)["reason"] == "no_vision"
    b = begin(0)
    call("commit", *ref, *token, data={"text": "late"}, fail=True)
    result = call("commit", *ref, "--token", b["token"],
                  data={"facts":{"addressNo":"ZX-4928","city":"Exampletown"},"summary":"Example property"})
    assert result["fields"][0]["addressNo"] == "ZX-4928"
    assert begin(0)["reuse"]
    assert call("defer", *ref, *token)["status"] == "stored"
    assert call("--json", "search", "--query", "ZX-4928", script="life_vault.py")[0]["id"] == a["recordId"]
    record = json.loads(next((root / "records").glob("*.json")).read_text())
    assert len(record["enrichments"]) == 1 and not record["evidence"][0].get("recognition")
    Path(a["path"]).write_bytes(b"tampered")
    call("status", *ref, fail=True)
    photo.write_bytes(b"other")
    config = root / "config.json"
    cfg = json.loads(config.read_text())
    cfg["enrichmentPolicy"].update(owner="background", autoEnrich=True)
    config.write_text(json.dumps(cfg))
    assert begin(0)["status"] == "background"
    cfg["enrichmentPolicy"].update(owner="agent", autoEnrich=False, maxEvidenceBytes=2)
    config.write_text(json.dumps(cfg))
    assert begin(0)["reason"] == "size_budget"
    print("PASS: concurrent claim, hook race, invalid/expired owner, no vision, commit, stale failure, duplicate, search, integrity, background, budget")
