"""T-002/T-036: cold clone to first query result, timed against 600s."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))
SCRIPT = ROOT / "scripts" / "cold_clone_check.sh"
TARGET_S = 600

CLONE_COMMANDS = [
    "git clone",
    "python3 -m venv",
    "pip install",
    "install_relate.sh",
    "--read-only",
]


def test_every_script_command_is_in_the_readme():
    assert SCRIPT.exists(), "scripts/cold_clone_check.sh does not exist"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for command in CLONE_COMMANDS:
        assert command in readme, f"{command} not documented in README.md"


def test_script_refuses_non_https_url():
    assert SCRIPT.exists(), "scripts/cold_clone_check.sh does not exist"
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True, text=True, timeout=30,
        env={**os.environ, "RELATETRACE_CLONE_URL": "/tmp/local-path"},
        check=False,
    )
    assert result.returncode != 0
    assert "https" in (result.stdout + result.stderr).lower()


def test_cold_clone_measurement():
    url = os.environ.get("RELATETRACE_CLONE_URL")
    if not url:
        import pytest

        pytest.skip("RELATETRACE_CLONE_URL not set")
    assert url.startswith("https://"), "clone URL must be https"
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True, text=True, timeout=900,
        env={**os.environ, "RELATETRACE_CLONE_URL": url},
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, f"cold clone failed: {output[-600:]}"
    assert "row count: 22" in result.stdout, f"count line missing: {result.stdout[-400:]}"
    elapsed = None
    for line in result.stdout.splitlines():
        if line.startswith("elapsed:"):
            elapsed = int(line.split(":", 1)[1].strip().rstrip("s"))
    assert elapsed is not None, f"elapsed line missing: {result.stdout[-400:]}"
    print(f"cold clone elapsed: {elapsed}s (target {TARGET_S}s)")
    outcome = {
        "test": "T-036",
        "measurement_valid": True,
        "measured": f"{elapsed} s",
        "target": "600 s (ASSUMPTION threshold, R-036)",
        "target_met": elapsed <= TARGET_S,
        "decision_ref": None,
        "elapsed_s": elapsed,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "cold_clone.json").write_text(
        json.dumps(outcome, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    assert elapsed <= TARGET_S, f"cold clone took {elapsed}s over target {TARGET_S}s"
