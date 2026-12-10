"""R-027/R-012: three consecutive demos, identical findings, each under 120s."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_three_demos_identical_findings_and_timing(tmp_path):
    env = dict(os.environ)
    env.pop("RELATE_AUTH", None)
    timings = []
    hashes = []
    gate_results = []
    for index in range(3):
        results_dir = tmp_path / f"res{index}"
        env["RELATETRACE_RESULTS_DIR"] = str(results_dir)
        started = time.monotonic()
        result = subprocess.run(
            ["bash", "scripts/demo.sh"],
            capture_output=True, text=True, cwd=ROOT, env=env, timeout=300, check=False,
        )
        elapsed = time.monotonic() - started
        timings.append(elapsed)
        assert result.returncode == 0, f"demo {index} failed: {result.stderr[-300:]}"
        demo = json.loads((results_dir / "demo.json").read_text())
        demo_path = ROOT / "results" / "demo.json"
        if demo_path.exists():
            demo_path.unlink()
        findings = sorted(
            (json.dumps(finding, sort_keys=True) for finding in demo["findings"])
        )
        import hashlib

        findings_hash = hashlib.sha256("\n".join(findings).encode()).hexdigest()
        hashes.append(findings_hash)
        gate_results.append(demo.get("gate", "pass"))
        assert elapsed < 120, f"demo {index} took {elapsed:.1f}s"
    print(f"timings: {[round(t, 2) for t in timings]}")
    print(f"findings hashes: {sorted(set(hashes))}")
    print(f"gate results: {gate_results}")
    assert len(set(hashes)) == 1, f"findings differ across runs: {hashes}"
    assert all(gate == "pass" for gate in gate_results)
