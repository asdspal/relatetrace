"""M4 gate: T-024, T-025, T-026 in one session on one served store."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.guardrail import GUARDRAIL_STATEMENT, check
from relatetrace.ingest import ingest_file
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
PASSED = []


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    store = tmp_path_factory.mktemp("m4gate") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    with bolt_driver.session() as session:
        row = session.run(
            "MATCH (s:Span {run_id: 'run-m1-pos', status: 'ERROR'}) "
            "RETURN s.args_hash AS ah, s.tool_name AS tool LIMIT 1"
        ).single()
    bolt_driver.close()
    try:
        yield server, row["ah"], row["tool"]
    finally:
        server.stop()


def test_t024_guardrail_policy_and_fail_closed(gate):
    server, ah, tool = gate
    invocations = []
    blocked = check("run-m1-pos", tool, ah, mcp_url=server.mcp_url, auth=server.auth,
                    invoke=lambda: invocations.append(1))
    assert blocked["status"] == "blocked"
    assert blocked["failed_span_id"] == "run-m1-pos-s00"
    assert invocations == []
    allowed = check("run-clean", tool, "0" * 16, mcp_url=server.mcp_url, auth=server.auth,
                    invoke=lambda: invocations.append(1))
    assert allowed["status"] == "allowed"
    assert invocations == [1]
    unavailable = check("run-m1-pos", tool, ah, mcp_url="http://127.0.0.1:1/mcp",
                        auth=server.auth, invoke=lambda: invocations.append(1))
    assert unavailable["status"] == "guardrail_unavailable"
    assert invocations == [1]  # the unavailable call invoked nothing
    PASSED.append("T-024")


def test_t025_statement_limit_and_latency_artifact(gate):
    assert GUARDRAIL_STATEMENT.strip().endswith("LIMIT 10")
    artifact = ROOT / "results" / "guardrail_latency.json"
    assert artifact.exists()
    data = json.loads(artifact.read_text(encoding="utf-8"))
    assert data["test"] == "T-025-p95"
    assert data["measurement_valid"] is True
    print(f"T-025 p95 measured {data['measured']} target_met={data['target_met']}")
    PASSED.append("T-025")


def test_t026_table_and_json_exit_zero(gate):
    env = dict(os.environ)
    for fmt in ("table", "json"):
        result = subprocess.run(
            [sys.executable, "-m", "relatetrace", "motifs", "--format", fmt],
            capture_output=True, text=True, cwd=ROOT, env=env, timeout=60, check=False,
        )
        assert result.returncode == 0, (fmt, result.stderr)
    PASSED.append("T-026")


def test_gate_covers_t_ids():
    for t_id in ("T-024", "T-025", "T-026"):
        assert t_id in PASSED, f"{t_id} not covered"
        print(f"{t_id} passed")
