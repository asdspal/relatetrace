"""python -m relatetrace guardrail --request-file (OD-013 item 3, OD-015 item 4)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("guardrailcli") / "store"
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


def _cli(env, request):
    return subprocess.run(
        [sys.executable, "-m", "relatetrace", "guardrail", "--request-file", str(request)],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=30,
        check=False,
    )


def test_blocked_run_names_failed_span_and_invokes_nothing(served, tmp_path):
    server, ah, tool = served
    env = dict(os.environ)
    env["RELATE_MCP_URL"] = server.mcp_url
    env["RELATE_AUTH"] = server.auth
    request = tmp_path / "req.json"
    request.write_text(json.dumps({"run": "run-m1-pos", "tool": tool, "ah": ah}))
    result = _cli(env, request)
    assert result.returncode == 0, result.stderr
    print(result.stdout)
    outcome = json.loads(result.stdout)
    assert outcome["status"] == "blocked"
    assert outcome["prior_failures"] == 1
    assert outcome["failed_span_id"] == "run-m1-pos-s00"
    assert outcome["invocations"] == 0


def test_allowed_run_invokes_once(served, tmp_path):
    server, _ah, tool = served
    env = dict(os.environ)
    env["RELATE_MCP_URL"] = server.mcp_url
    env["RELATE_AUTH"] = server.auth
    request = tmp_path / "req.json"
    request.write_text(json.dumps({"run": "run-clean", "tool": tool, "ah": "0" * 16}))
    result = _cli(env, request)
    assert result.returncode == 0, result.stderr
    outcome = json.loads(result.stdout)
    assert outcome["status"] == "allowed"
    assert outcome["invocations"] == 1


def test_unknown_key_rejected_before_any_mcp_call(served, tmp_path):
    server, ah, tool = served
    env = dict(os.environ)
    # an unreachable URL proves the rejection happens before any MCP call:
    # if a call were attempted, the error would be a connection error instead
    env["RELATE_MCP_URL"] = "http://127.0.0.1:1/mcp"
    env["RELATE_AUTH"] = server.auth
    request = tmp_path / "req.json"
    request.write_text(json.dumps({"run": "run-m1-pos", "tool": tool, "ah": ah, "extra": 1}))
    result = _cli(env, request)
    assert result.returncode != 0
    assert "unknown" in (result.stderr + result.stdout).lower()
    assert "invocations" not in result.stdout


def test_malformed_args_hash_rejected(served, tmp_path):
    server, _ah, tool = served
    env = dict(os.environ)
    env["RELATE_MCP_URL"] = "http://127.0.0.1:1/mcp"
    env["RELATE_AUTH"] = server.auth
    request = tmp_path / "req.json"
    request.write_text(json.dumps({"run": "run-m1-pos", "tool": tool, "ah": "UPPERCASED12345"}))
    result = _cli(env, request)
    assert result.returncode != 0
