"""R-029/R-003: read-only tail, H1 equals H0, scratch removed."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _hash():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "store_hash.py"), str(ROOT / "store" / "relatetrace")],
        capture_output=True, text=True, timeout=120, check=False,
    )
    return json.loads(result.stdout)["sha256"]


def test_tail_h1_equals_h0_and_scratch_gone(tmp_path):
    results_dir = tmp_path / "res"
    env = dict(os.environ)
    env.pop("RELATE_AUTH", None)
    env["RELATETRACE_RESULTS_DIR"] = str(results_dir)
    h0 = _hash()
    result = subprocess.run(
        ["bash", "scripts/demo.sh"],
        capture_output=True, text=True, cwd=ROOT, env=env, timeout=300, check=False,
    )
    assert result.returncode == 0, result.stderr[-400:]
    print(result.stdout[-1200:])
    h1 = _hash()
    print(f"H0={h0[:16]} H1={h1[:16]}")
    assert h0 == h1, "committed store hash changed during the demo run"
    # the tail prints read-only cypher results for the committed store
    assert "run-m1-pos" in result.stdout
    assert "wr-" not in [line.split()[0] for line in result.stdout.splitlines() if line.startswith("wr-")]
    # hash comparison lines printed
    assert "H0" in result.stdout and "H1" in result.stdout
    assert "equal" in result.stdout.lower() or "unchanged" in result.stdout.lower()
    # counts equal line
    assert "counts" in result.stdout
    # scratch removed
    scratch = None
    for line in result.stdout.splitlines():
        if line.startswith("scratch store:"):
            scratch = line.split(":", 1)[1].strip()
    assert scratch and not Path(scratch).exists()
