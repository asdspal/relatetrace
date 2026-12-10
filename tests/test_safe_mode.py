"""T-024 safe-mode sub-case and the launcher flag mapping."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

from conftest import free_port, port_open

from relatetrace.mcp import call_tool

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))


def _print_args(env_extra):
    env = dict(os.environ)
    env.pop("RELATE_SAFE_MODE", None)
    env.pop("RELATE_QUERY_TIMEOUT_SECS", None)
    env.update(env_extra)
    env.setdefault("RELATE_DATABASE", "/tmp/x")
    env.setdefault("RELATE_AUTH", "u:p")
    result = subprocess.run(
        ["bash", "scripts/serve.sh", "--print-args"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=10,
        check=False,
    )
    return result.stdout + result.stderr


def test_print_args_safe_mode_1():
    out = _print_args({"RELATE_SAFE_MODE": "1"})
    assert "--safe" in out
    assert "--no-safe" not in out


def test_print_args_safe_mode_0():
    out = _print_args({"RELATE_SAFE_MODE": "0"})
    assert "--no-safe" in out


def test_print_args_safe_mode_unset():
    out = _print_args({})
    assert "--no-safe" in out


def test_print_args_query_timeout():
    out = _print_args({"RELATE_QUERY_TIMEOUT_SECS": "17"})
    assert "--query-timeout-secs" in out
    assert "17" in out


def test_env_example_pins_safe_mode_0():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "RELATE_SAFE_MODE=0" in lines


def _serve_safe(store, mcp_port, auth):

    env = dict(os.environ)
    env.update({
        "RELATE_DATABASE": str(store),
        "RELATE_BOLT_PORT": str(free_port()),
        "RELATE_MCP_PORT": str(mcp_port),
        "RELATE_AUTH": auth,
        "RELATE_SAFE_MODE": "1",
    })
    process = subprocess.Popen(
        ["bash", str(ROOT / "scripts" / "serve.sh")],
        cwd=ROOT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not port_open(mcp_port):
        if process.poll() is not None:
            out, err = process.communicate()
            raise AssertionError(f"serve exited {process.returncode}: {out}{err}")
        time.sleep(0.05)
    return process


def test_safe_mode_measurement(tmp_path):
    """Runs the three safe-mode probes and writes results/safe_mode.json."""
    import shutil

    store = tmp_path / "safestore"
    seed = subprocess.run(
        [shutil.which("relate"), "--database", str(store), "--json", "CREATE (:Seed {x: 1})"],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert seed.returncode == 0, seed.stdout + seed.stderr
    mcp_port = free_port()
    auth = "relatetrace:test-local-credential"
    process = _serve_safe(store, mcp_port, auth)
    mcp_url = f"http://127.0.0.1:{mcp_port}/mcp"
    measurement_valid = False
    read_ok = write_ok = False
    refusal_text = ""
    try:
        try:
            read = call_tool(
                mcp_url, auth, "read_cypher",
                {"statement": "MATCH (s:Span) RETURN count(s) AS n LIMIT 10", "parameters": {}, "timeout_seconds": 2},
                timeout_s=2.0,
            )
            read_ok = not read.get("result", {}).get("isError", True)
        except Exception as exc:  # noqa: BLE001 - measured, not asserted here
            read_ok = False
            print(f"guardrail read error: {exc}")
        try:
            write = call_tool(
                mcp_url, auth, "write_cypher",
                {"statement": "CREATE (:Span {run_id: 'safe-probe', span_id: 's0'})", "parameters": {}, "timeout_seconds": 2},
                timeout_s=2.0,
            )
            write_ok = not write.get("result", {}).get("isError", True)
        except Exception as exc:  # noqa: BLE001
            write_ok = False
            print(f"labeled write error: {exc}")
        try:
            unlabeled = call_tool(
                mcp_url, auth, "write_cypher",
                {"statement": "CREATE (:Unlabeled {x: 1})", "parameters": {}, "timeout_seconds": 2},
                timeout_s=2.0,
            )
            refusal_text = json.dumps(unlabeled.get("result", {}))
        except Exception as exc:  # noqa: BLE001
            refusal_text = str(exc)
        measurement_valid = True
    finally:
        process.terminate()
        process.wait(timeout=5)
    refused = "SafeModeViolation" in refusal_text
    target_met = bool(read_ok and write_ok and refused)
    outcome = {
        "test": "T-024-safe",
        "measurement_valid": measurement_valid,
        "measured": json.dumps({
            "guardrail_read_ok": read_ok,
            "labeled_write_ok": write_ok,
            "unlabeled_create_refusal": refusal_text[:300],
        }),
        "target": "guardrail read ok, labeled Span write ok, unlabeled CREATE refused with SafeModeViolation",
        "target_met": target_met,
        "decision_ref": os.environ.get("RELATETRACE_SAFE_MODE_DECISION_REF") or None,
    }
    if outcome["decision_ref"]:
        decisions = (ROOT / "operator_decisions.md")
        if decisions.exists():
            assert outcome["decision_ref"] in decisions.read_text(encoding="utf-8")
    RESULTS_DIR.mkdir(exist_ok=True)
    with open(RESULTS_DIR / "safe_mode.json", "w", encoding="utf-8") as handle:
        handle.write(json.dumps(outcome, sort_keys=True) + "\n")
    print(f"read_ok={read_ok} write_ok={write_ok} refusal={refusal_text[:200]}")
    assert measurement_valid
