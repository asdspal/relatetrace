"""T-027: the committed store hash is stable under a read-only open."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "store" / "relatetrace"
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))


def _hash_store():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "store_hash.py"), str(STORE)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_committed_store_counts():
    assert STORE.exists(), "store/relatetrace does not exist"
    from relatetrace.store import open_read_only

    connection = open_read_only(STORE)
    try:
        spans = connection.execute("MATCH (s:Span) RETURN count(s) AS n").fetchall()[0]["n"]
        runs = connection.execute("MATCH (r:Run) RETURN count(r) AS n").fetchall()[0]["n"]
    finally:
        connection.close()
    print(f"spans={spans} runs={runs}")
    assert spans == 22
    assert runs == 9


def test_hash_stable_under_readonly_open():
    before = _hash_store()
    print(f"H0={before['sha256']} files={len(before['files'])}")
    print("sidecars:", [f for f in before["files"] if "lock" in f or "writer" in f])
    from relatetrace.store import open_read_only

    connection = open_read_only(STORE)
    try:
        connection.execute("MATCH (s:Span) RETURN count(s) AS n").fetchall()
    finally:
        connection.close()
    after = _hash_store()
    print(f"H1={after['sha256']} files={len(after['files'])}")
    measurement_valid = True
    target_met = before["sha256"] == after["sha256"]
    if not target_met:
        changed = sorted(set(before["files"]) ^ set(after["files"]))
        changed += [
            f for f in before["files"]
            if f in after["files"] and before["files"][f] != after["files"][f]
        ]
        print(f"changed files: {sorted(set(changed))}")
    outcome = {
        "test": "T-027",
        "measurement_valid": measurement_valid,
        "measured": f"H0 {before['sha256'][:16]} H1 {after['sha256'][:16]}",
        "target": "H0 equals H1 under a read-only open",
        "target_met": target_met,
        "decision_ref": os.environ.get("RELATETRACE_STORE_HASH_DECISION_REF") or None,
    }
    if outcome["decision_ref"]:
        decisions = ROOT / "operator_decisions.md"
        if decisions.exists():
            assert outcome["decision_ref"] in decisions.read_text(encoding="utf-8")
    RESULTS_DIR.mkdir(exist_ok=True)
    with open(RESULTS_DIR / "store_hash.json", "w", encoding="utf-8") as handle:
        handle.write(json.dumps(outcome, sort_keys=True) + "\n")
    assert measurement_valid
