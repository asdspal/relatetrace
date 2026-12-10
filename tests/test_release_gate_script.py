"""R-001: release gate script covers the 36 rows and the evidence rules."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_gate.sh"
sys.path.insert(0, str(ROOT / "scripts"))
import gate_state
import gate_table

EXPECTED_ORDER = [f"T-{n:03d}" for n in range(1, 37)]


def script_text():
    assert SCRIPT.exists(), "scripts/release_gate.sh does not exist"
    return SCRIPT.read_text(encoding="utf-8")


def test_36_rows_in_section4_order():
    assert len(gate_table.ROWS) == 36
    assert gate_table.ROW_ORDER == EXPECTED_ORDER, (
        f"row order differs: {gate_table.ROW_ORDER}"
    )
    # every row's pytest files exist
    for row_id, files, _outcome in gate_table.ROWS:
        for f in files:
            assert (ROOT / f).exists(), f"{row_id}: missing {f}"


def test_t025_combination_cases():
    # all-pass case: synthetic T-025-d outcome with target_met true
    assert gate_table.combine_t025(["PASS", "PASS", "PASS"]) == "PASS"
    # p95 pass with exhaustion NARROWED: overall NARROWED
    assert gate_table.combine_t025(["PASS", "PASS", "NARROWED"]) == "NARROWED"
    # a T-025-d FAIL dominates
    assert gate_table.combine_t025(["PASS", "PASS", "FAIL"]) == "FAIL"
    assert gate_table.combine_t025(["NARROWED", "PASS", "FAIL"]) == "FAIL"


def test_t025_d_allpass_synthetic_outcome_classifies_pass():
    outcome = {"test": "T-025-d", "measurement_valid": True, "target_met": True,
               "measured": "x", "decision_ref": None}
    state, code = gate_state.classify(outcome, "")
    assert (state, code) == ("PASS", 0)


def test_decision_reference_retention():
    """An OD id in the decisions file keeps a T-024-safe outcome NARROWED."""
    decisions = "OD-042 some operator decision text"
    outcome = {"test": "T-024-safe", "measurement_valid": True, "target_met": False,
               "measured": "x", "decision_ref": "OD-042"}
    state, code = gate_state.classify(outcome, decisions)
    assert (state, code) == ("NARROWED", 0)
    # and a null decision_ref stays FAIL, never silently narrowed
    outcome["decision_ref"] = None
    state, code = gate_state.classify(outcome, decisions)
    assert (state, code) == ("FAIL", 1)


def test_script_phases_in_order():
    text = script_text()
    evidence_idx = text.index("committed evidence")
    fresh_idx = text.index("fresh measurements")
    rows_idx = text.index("gate rows")
    tree_idx = text.index("committed tree")
    assert evidence_idx < fresh_idx < rows_idx < tree_idx, (
        "phases out of order: committed evidence, fresh measurements, rows, tree"
    )
    # scale_claims runs in the committed-evidence phase, before fresh measurements
    claims_idx = text.index("test_scale_claims.py")
    assert claims_idx < fresh_idx


def test_script_writes_only_under_fresh_results_dir():
    text = script_text()
    assert 'RELATETRACE_RESULTS_DIR="$fresh"' in text
    assert 'mktemp -d' in text
    # single EXIT trap on the clone/fresh line
    trap_lines = [line for line in text.splitlines() if "trap" in line and "EXIT" in line]
    assert len(trap_lines) == 1, f"expected exactly one EXIT trap: {trap_lines}"
    assert "clone" in trap_lines[0] and "fresh" in trap_lines[0]
    # decision references pass through
    assert "RELATETRACE_SAFE_MODE_DECISION_REF" in text
    assert "RELATETRACE_STORE_HASH_DECISION_REF" in text
    # required variables
    for var in ("RELATETRACE_CLONE_URL", "RELATETRACE_REPO", "VIDEO_PATH"):
        assert var in text
    # https only
    assert "https://" in text
    # classification happens before the shell exits, using gate_state.py
    assert "gate_state.py" in text
    # claim scope line printed after the table
    assert "claim-scope" in text


def test_script_requires_exported_variables():
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True, text=True, timeout=30,
        env={"PATH": "/usr/bin:/bin"},
        check=False,
    )
    assert result.returncode == 2
    assert "RELATETRACE_CLONE_URL" in result.stderr


def test_narrowed_rows_restricted():
    assert gate_table.NARROWED_ALLOWED == {"T-025", "T-036"}
    text = script_text()
    assert "narrowed-row-not-allowed" in text


def test_outcome_files_read_by_gate_state_before_exit():
    """Fresh outcome files must exist for classification: the measurement
    pytest run precedes the row loop in the script, and the EXIT trap is the
    only cleanup, so files survive until after classification."""
    text = script_text()
    measurements_idx = text.index("test_guardrail_latency.py")
    rows_idx = text.index("gate rows")
    assert measurements_idx < rows_idx
    for outcome_file in ("guardrail_latency.json", "scale_p95.json", "exhaustion.json",
                         "cold_clone.json", "safe_mode.json", "store_hash.json"):
        assert outcome_file in text, f"{outcome_file} not classified in the script"


def test_demo_runs_write_under_fresh_only(tmp_path):
    """OD-017 item 5: three demo runs with RELATETRACE_RESULTS_DIR set leave
    the committed results/ byte-identical."""
    import hashlib

    def committed_hashes():
        hashes = {}
        for f in sorted((ROOT / "results").glob("*.json")):
            hashes[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        return hashes

    before = committed_hashes()
    results_dir = tmp_path / "freshdemo"
    import os

    env = dict(os.environ)
    env.pop("RELATE_AUTH", None)
    env["RELATETRACE_RESULTS_DIR"] = str(results_dir)
    for _ in range(3):
        result = subprocess.run(
            ["bash", "scripts/demo.sh"],
            capture_output=True, text=True, cwd=ROOT, env=env, timeout=300, check=False,
        )
        assert result.returncode == 0, result.stderr[-200:]
    after = committed_hashes()
    assert before == after, "committed results changed across three demo runs"
    # the demo outcome landed only under the fresh dir
    assert (results_dir / "demo.json").exists()
    assert not (ROOT / "results" / "demo.json").exists()
