"""Reduced access-path probe at 1x scale (1633 spans)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from relatetrace.ingest import ingest_file
from relatetrace.mcp import read_cypher
from relatetrace.queries import WINDOW_QUERY
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
RESULTS = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results")) / "access_probe.json"
GUARDRAIL_STATEMENT = (
    "MATCH (s:Span {run_id: $run, tool_name: $tool, args_hash: $ah, status: 'ERROR'}) "
    "RETURN count(s) AS prior_failures, collect(s.error_type)[0] AS error_type LIMIT 10"
)


def relate_bin():
    import shutil

    binary = os.environ.get("RELATE_BIN") or shutil.which("relate")
    assert binary, "relate binary is not on PATH"
    return binary


def test_window_query_parameters():
    assert "$run" in WINDOW_QUERY
    assert "$window_ms" in WINDOW_QUERY
    assert "$repeats" in WINDOW_QUERY
    assert WINDOW_QUERY.count("$") == 3 or all(
        WINDOW_QUERY.count(p) >= 1 for p in ("$run", "$window_ms", "$repeats")
    )


def test_access_probe_at_1x(relate_server, tmp_path):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    bolt_driver = driver()
    mcp_url = relate_server.mcp_url
    auth = relate_server.auth
    try:
        with bolt_driver.session() as session:
            session.run(
                "CREATE RANGE INDEX span_guardrail IF NOT EXISTS FOR (s:Span) "
                "ON (s.run_id, s.tool_name, s.args_hash, s.status)"
            ).consume()
            session.run(
                "CREATE RANGE INDEX span_m2 IF NOT EXISTS FOR (s:Span) "
                "ON (s.run_id, s.tool_name, s.args_hash, s.started_ms)"
            ).consume()

        generated = tmp_path / "scale1633.json"
        build = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "scale_store.py"), "--spans", "1633", "--out", str(generated)],
            capture_output=True, text=True, timeout=120, check=False,
        )
        assert build.returncode == 0, build.stderr
        ingest_file(generated, bolt_driver)
        with bolt_driver.session() as session:
            count = session.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"]
        assert count == 1633

        with bolt_driver.session() as session:
            run_row = session.run(
                "MATCH (r:Run) RETURN r.run_id AS run_id ORDER BY r.run_id LIMIT 1"
            ).single()
            failed = session.run(
                "MATCH (s:Span {status: 'ERROR'}) "
                "RETURN s.run_id AS run_id, s.tool_name AS tool, s.args_hash AS ah LIMIT 1"
            ).single()
        window_run = run_row["run_id"]
        guard = {"run": failed["run_id"], "tool": failed["tool"], "ah": failed["ah"]}
        assert window_run and not window_run.startswith("wr-")
        assert guard["run"] and guard["tool"] and guard["ah"]

        started = time.monotonic()
        for _ in range(20):
            read_cypher(mcp_url, auth, GUARDRAIL_STATEMENT, guard, timeout_s=2.0)
        guardrail_wall_s = time.monotonic() - started
    finally:
        bolt_driver.close()
    relate_server.stop()

    def profile(statement, params):
        command = [relate_bin(), "--database", str(relate_server.store), "--json"]
        for key, value in params.items():
            rendered = json.dumps(value) if isinstance(value, str) else str(value)
            command += ["--param", f"{key}={rendered}"]
        command.append(f"PROFILE {statement}")
        result = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
        return {"command_exit": result.returncode, "stdout": result.stdout, "stderr": result.stderr}

    window_profile = profile(
        WINDOW_QUERY, {"run": window_run, "window_ms": 60000, "repeats": 3}
    )
    guard_profile = profile(GUARDRAIL_STATEMENT, guard)

    outcome = {
        "span_count": count,
        "guardrail_wall_s_20_calls": guardrail_wall_s,
        "window": {
            "bound": {"run": window_run, "window_ms": 60000, "repeats": 3},
            **window_profile,
        },
        "guardrail": {"bound": guard, **guard_profile},
    }
    RESULTS.write_text(json.dumps(outcome, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for name, prof in (("window", window_profile), ("guardrail", guard_profile)):
        assert prof["command_exit"] == 0, f"{name}: {prof['stderr'][-500:]}"
        assert len(prof["stdout"]) > 0


def walk_plan(node):
    yield node
    for child in node.get("children", []):
        yield from walk_plan(child)


def test_access_probe_results_file():
    data = json.loads(RESULTS.read_text(encoding="utf-8"))
    assert data["span_count"] == 1633
    assert data["guardrail_wall_s_20_calls"] > 0
    for name in ("window", "guardrail"):
        prof = data[name]
        assert prof["bound"]["run"]
        envelope = json.loads(prof["stdout"])
        operators = list(walk_plan(envelope["plan"]))
        names = [op["operatorType"] for op in operators]
        assert names and all(isinstance(n, str) and n for n in names)
        rows = [op.get("args", {}).get("Rows", 0) for op in operators]
        assert any(r > 0 for r in rows), f"{name} PROFILE reports zero rows everywhere"
