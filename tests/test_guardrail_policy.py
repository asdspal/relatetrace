"""T-024 core: credential, policy, and bind rules for the guardrail endpoint."""
from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.guardrail import check
from relatetrace.ingest import ingest_file
from relatetrace.mcp import call_tool
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("guardrail") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    bolt_driver.close()
    try:
        yield server
    finally:
        server.stop()


def test_no_credential_returns_401(served):
    request = urllib.request.Request(
        served.mcp_url,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(request, timeout=3)
    assert excinfo.value.code == 401


def test_wrong_credential_returns_401(served):
    request = urllib.request.Request(
        served.mcp_url,
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Basic cmVsYXRlOndyb25n",
        },
    )
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(request, timeout=3)
    assert excinfo.value.code == 401


def test_create_through_read_cypher_refused(served):
    envelope = call_tool(
        served.mcp_url,
        served.auth,
        "read_cypher",
        {"statement": "CREATE (:Nope {x: 1})", "parameters": {}, "timeout_seconds": 2},
        timeout_s=2.0,
    )
    result = envelope.get("result", {})
    assert result.get("isError") is True
    assert "Only MATCH queries are allowed" in json.dumps(result)


def test_guardrail_prior_failures_one_for_failed_action(served):
    invocations = []
    outcome = check(
        "run-m1-pos",
        "run_tests",
        _args_hash_for(served, "run-m1-pos"),
        mcp_url=served.mcp_url,
        auth=served.auth,
        invoke=lambda: invocations.append(1),
    )
    assert outcome["prior_failures"] == 1
    assert outcome["status"] == "blocked"
    assert invocations == []


def test_guardrail_zero_for_clean_action(served):
    invocations = []
    outcome = check(
        "run-clean",
        "run_tests",
        "0" * 64,
        mcp_url=served.mcp_url,
        auth=served.auth,
        invoke=lambda: invocations.append(1),
    )
    assert outcome["prior_failures"] == 0
    assert outcome["status"] == "allowed"
    assert invocations == [1]


def _args_hash_for(server, run_id):
    bolt_driver = driver()
    with bolt_driver.session() as session:
        row = session.run(
            "MATCH (s:Span {run_id: $run, status: 'ERROR'}) RETURN s.args_hash AS hash LIMIT 1",
            run=run_id,
        ).single()
    bolt_driver.close()
    return row["hash"] if row else "0" * 64


def test_ports_bound_to_loopback_only(served):
    out = subprocess.run(
        ["ss", "-ltn"], capture_output=True, text=True, timeout=5, check=False
    ).stdout
    for port in (str(served.bolt_port), str(served.mcp_port)):
        lines = [line for line in out.splitlines() if f":{port}" in line]
        assert lines, f"port {port} not listening"
        for line in lines:
            local = line.split()[3]
            assert local.startswith("127.0.0.1:"), line


def test_guardrail_source_names_no_write_tools():
    source = (ROOT / "relatetrace" / "guardrail.py").read_text(encoding="utf-8")
    assert "write_cypher" not in source
    assert "get_schema" not in source
