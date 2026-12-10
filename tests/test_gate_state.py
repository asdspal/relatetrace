"""scripts/gate_state.py classification rules (milestones.md section 4)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "gate_state.py"


def run_gate(tmp_path, outcome, extra_args=()):
    path = tmp_path / "outcome.json"
    if outcome is not None:
        path.write_text(json.dumps(outcome))
    else:
        path.write_text("not json")
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path), *extra_args],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def base(test, **overrides):
    outcome = {
        "test": test,
        "measurement_valid": True,
        "measured": "5 ms",
        "target": "200 ms",
        "target_met": True,
        "decision_ref": None,
    }
    outcome.update(overrides)
    return outcome


def test_invalid_measurement_is_fail(tmp_path):
    result = run_gate(tmp_path, base("T-025-p95", measurement_valid=False))
    assert result.returncode == 1
    assert "FAIL" in result.stdout


def test_malformed_file_is_fail(tmp_path):
    result = run_gate(tmp_path, None)
    assert result.returncode == 1
    assert "FAIL" in result.stdout


def test_target_met_true_is_pass(tmp_path):
    result = run_gate(tmp_path, base("T-025-p95"))
    assert result.returncode == 0
    assert "PASS" in result.stdout


def test_latency_row_narrowed_when_target_missed(tmp_path):
    for test in ("T-025-p95", "T-025-d", "T-036"):
        result = run_gate(tmp_path, base(test, target_met=False, measured="250 ms"))
        assert result.returncode == 0, test
        assert "NARROWED" in result.stdout, test
        assert "250 ms" in result.stdout


def test_safe_row_without_decision_ref_is_fail(tmp_path):
    result = run_gate(tmp_path, base("T-024-safe", target_met=False, decision_ref=None))
    assert result.returncode == 1
    assert "FAIL" in result.stdout


def test_safe_row_with_unknown_decision_ref_is_fail(tmp_path):
    result = run_gate(tmp_path, base("T-024-safe", target_met=False, decision_ref="OD-999"))
    assert result.returncode == 1
    assert "FAIL" in result.stdout


def test_safe_row_with_known_decision_ref_is_narrowed(tmp_path):
    decisions = tmp_path / "decisions.md"
    decisions.write_text("OD-042 accepts the measured safe-mode text.\n")
    result = run_gate(
        tmp_path,
        base("T-024-safe", target_met=False, decision_ref="OD-042"),
        extra_args=("--decisions", str(decisions)),
    )
    assert result.returncode == 0
    assert "NARROWED" in result.stdout
    assert "OD-042" in result.stdout


def test_output_line_shape(tmp_path):
    result = run_gate(tmp_path, base("T-025-p95", measured="4 ms"))
    line = result.stdout.strip().splitlines()[0]
    parts = line.split()
    assert parts[0] == "T-025-p95"
    assert parts[1] in ("PASS", "NARROWED", "FAIL")


def test_other_row_with_missed_target_is_fail(tmp_path):
    result = run_gate(tmp_path, base("T-027", target_met=False, decision_ref=None))
    assert result.returncode == 1
    assert "FAIL" in result.stdout
