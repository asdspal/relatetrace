"""R-028: the four demo outcomes, including the observable guardrail block."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))


@pytest.fixture(scope="module")
def demo_run(tmp_path_factory):
    results_dir = tmp_path_factory.mktemp("demo-outcomes")
    env = dict(os.environ)
    env.pop("RELATE_AUTH", None)
    env["RELATETRACE_RESULTS_DIR"] = str(results_dir)
    result = subprocess.run(
        ["bash", "scripts/demo.sh"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-500:]
    print(result.stdout[-900:])
    artifact = results_dir / "demo.json"
    assert artifact.exists(), "demo.json not written"
    return json.loads(artifact.read_text(encoding="utf-8"))


def test_outcome_a_repeated_failed_action(demo_run):
    outcome = demo_run["outcomes"]["repeated_failed_action"]
    assert outcome["passed"] is True
    assert outcome["prior_error_span"] == "run-m1-pos-s00"
    assert outcome["tool_name"] == "run_tests"
    assert outcome["args_hash"]


def test_outcome_b_dropped_constraint(demo_run):
    outcome = demo_run["outcomes"]["dropped_constraint"]
    assert outcome["passed"] is True
    assert outcome["motif"] == "M4"
    assert outcome["constraint"]


def test_outcome_c_unsupported_claim(demo_run):
    outcome = demo_run["outcomes"]["unsupported_claim"]
    assert outcome["passed"] is True
    assert outcome["motif"] == "M3"
    assert outcome["spans"]


def test_outcome_d_guardrail_block_observable(demo_run):
    outcome = demo_run["outcomes"]["guardrail_block"]
    assert outcome["passed"] is True
    assert outcome["status"] == "blocked"
    assert outcome["failed_span_id"] == "run-m1-pos-s00"
    assert outcome["invocations"] == 0
    assert outcome["prior_failures"] == 1


def test_advisory_text_does_not_satisfy_the_block():
    """A text-only advisory status fails outcome (d) even if it says blocked-ish words."""
    from relatetrace.demo import evaluate_outcomes

    step_results = {
        "fixture_runs": ["run-m1-pos"],
        "guardrail": {"status": "advisory: this call looks risky", "invocations": 1, "prior_failures": 1},
        "motifs": [],
        "error_span": {"span_id": "run-m1-pos-s00", "tool_name": "run_tests", "args_hash": "a" * 16},
    }
    outcomes = evaluate_outcomes(step_results)
    assert outcomes["guardrail_block"]["passed"] is False


def test_unavailable_microcopy():
    from relatetrace.demo import UNAVAILABLE_MESSAGE

    assert "serve" in UNAVAILABLE_MESSAGE
    assert "RELATE_MCP_URL" in UNAVAILABLE_MESSAGE
    assert "RELATE_AUTH" in UNAVAILABLE_MESSAGE
    assert "not invoked" in UNAVAILABLE_MESSAGE.lower() or "was not invoked" in UNAVAILABLE_MESSAGE
