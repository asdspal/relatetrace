"""R-024 scale measurement: access path, p95 latency, RSS at 1x and 10x."""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from relatetrace.guardrail import GUARDRAIL_STATEMENT, check
from relatetrace.ingest import ingest_file
from relatetrace.queries import WINDOW_QUERY
from relatetrace.store import driver
from tests.conftest import launch_relate

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))
SIZES = [1633, 16330]
TARGET_P95_MS = 200.0


def nearest_rank_p95(samples):
    ordered = sorted(samples)
    rank = math.ceil(0.95 * len(ordered))
    return ordered[rank - 1]


def relate_bin():
    binary = os.environ.get("RELATE_BIN") or shutil.which("relate")
    assert binary, "relate binary is not on PATH"
    return binary


def walk_plan(node):
    yield node
    for child in node.get("children", []):
        yield from walk_plan(child)


def profile(store, statement, params):
    command = [relate_bin(), "--database", str(store), "--json"]
    for key, value in params.items():
        rendered = json.dumps(value) if isinstance(value, str) else str(value)
        command += ["--param", f"{key}={rendered}"]
    command.append(f"PROFILE {statement}")
    result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, f"PROFILE failed: {result.stderr[-500:]}"
    envelope = json.loads(result.stdout)
    operators = list(walk_plan(envelope["plan"]))
    return {
        "bound": params,
        "operators": [op["operatorType"] for op in operators],
        "rows": [op.get("args", {}).get("Rows", 0) for op in operators],
    }


def serve_rss_kb(server):
    """Resident memory of the relate serve child process in kilobytes."""
    children = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode()
        except OSError:
            continue
        if "relate" in cmdline and "serve" in cmdline and str(server.store) in cmdline:
            children.append(int(entry.name))
    assert children, "no relate serve child found in /proc"
    total_kb = 0
    for pid in children:
        status = Path(f"/proc/{pid}/status").read_text()
        for line in status.splitlines():
            if line.startswith("VmRSS:"):
                total_kb += int(line.split()[1])
    return total_kb


def measure_size(size, tmp_path):
    store = tmp_path / f"store{size}"
    server = launch_relate(store)
    try:
        os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
        os.environ["RELATE_AUTH"] = server.auth
        bolt_driver = driver()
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

            generated = tmp_path / f"scale{size}.json"
            build = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "scale_store.py"),
                 "--spans", str(size), "--out", str(generated),
                 "--run-prefix", f"scale{size}"],
                capture_output=True, text=True, timeout=300, check=False,
            )
            assert build.returncode == 0, build.stderr
            started = time.monotonic()
            ingest_file(generated, bolt_driver)
            build_wall_s = round(time.monotonic() - started, 3)
            with bolt_driver.session() as session:
                count = session.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"]
                run_row = session.run(
                    "MATCH (r:Run) RETURN r.run_id AS run_id ORDER BY r.run_id LIMIT 1"
                ).single()
                failed = session.run(
                    "MATCH (s:Span {status: 'ERROR'}) "
                    "RETURN s.run_id AS run_id, s.tool_name AS tool, s.args_hash AS ah LIMIT 1"
                ).single()
            assert count == size, f"stored span count {count} != {size}"
            window_run = run_row["run_id"]
            guard = {"run": failed["run_id"], "tool": failed["tool"], "ah": failed["ah"]}
            assert window_run and not window_run.startswith("wr-")
            assert guard["run"] and guard["tool"] and guard["ah"]
            # the bound runs exist in this store (OD-017 item 3)
            with bolt_driver.session() as session:
                for run_id in (window_run, guard["run"]):
                    exists = session.run(
                        "MATCH (r:Run {run_id: $run}) RETURN count(r) AS n", run=run_id
                    ).single()["n"]
                    assert exists == 1, f"bound run {run_id} missing from its own store"

            samples = []
            measurement_valid = True
            try:
                for _ in range(20):
                    start = time.monotonic()
                    outcome = check(
                        guard["run"], guard["tool"], guard["ah"],
                        mcp_url=server.mcp_url, auth=server.auth,
                        invoke=lambda: None,
                    )
                    samples.append(round((time.monotonic() - start) * 1000, 3))
                    if outcome["status"] == "guardrail_unavailable":
                        measurement_valid = False
            except Exception as exc:  # noqa: BLE001 - invalid measurement, not a miss
                measurement_valid = False
                print(f"guardrail measurement error at {size}: {exc}")
            p95 = round(nearest_rank_p95(samples), 3) if len(samples) == 20 else None
        finally:
            bolt_driver.close()
        rss_kb = serve_rss_kb(server)
    finally:
        server.stop()

    window_prof = profile(store, WINDOW_QUERY, {"run": window_run, "window_ms": 60000, "repeats": 3})
    guard_prof = profile(store, GUARDRAIL_STATEMENT, guard)
    return {
        "span_count": count,
        "build_wall_s": build_wall_s,
        "window": window_prof,
        "guardrail": guard_prof,
        "guardrail_p95_ms": p95,
        "guardrail_samples_ms": samples,
        "guardrail_measurement_valid": measurement_valid and len(samples) == 20,
        "serve_rss_kb": rss_kb,
    }


def test_scale_measurement(tmp_path):
    outcome = {"sizes": {}}
    for size in SIZES:
        print(f"measuring {size} spans...")
        outcome["sizes"][str(size)] = measure_size(size, tmp_path / f"m{size}")
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "scale.json").write_text(
        json.dumps(outcome, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    largest = outcome["sizes"][str(SIZES[-1])]
    p95 = largest["guardrail_p95_ms"]
    p95_file = {
        "test": "T-025-p95",
        "measurement_valid": largest["guardrail_measurement_valid"],
        "measured": f"{p95} ms" if p95 is not None else "measurement invalid",
        "target": "200 ms (ASSUMPTION threshold, R-025)",
        "target_met": (p95 is not None and p95 < TARGET_P95_MS) or None,
        "decision_ref": None,
    }
    (RESULTS_DIR / "scale_p95.json").write_text(
        json.dumps(p95_file, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    for size in SIZES:
        entry = outcome["sizes"][str(size)]
        print(f"{size}: build {entry['build_wall_s']}s, p95 {entry['guardrail_p95_ms']} ms, "
              f"rss {entry['serve_rss_kb']} kB")
        print(f"  window operators: {entry['window']['operators']}")
        print(f"  guardrail operators: {entry['guardrail']['operators']}")
        assert entry["guardrail_measurement_valid"], f"measurement invalid at {size}"


def test_scale_results_file():
    data = json.loads((RESULTS_DIR / "scale.json").read_text(encoding="utf-8"))
    assert set(data["sizes"]) == {"1633", "16330"}
    for size, entry in data["sizes"].items():
        assert entry["span_count"] == int(size)
        assert entry["build_wall_s"] > 0
        assert entry["serve_rss_kb"] > 0
        for name in ("window", "guardrail"):
            prof = entry[name]
            assert prof["operators"] and all(isinstance(n, str) and n for n in prof["operators"])
            assert any(r > 0 for r in prof["rows"]), f"{name} at {size}: zero rows everywhere"
            assert prof["bound"]["run"] and not prof["bound"]["run"].startswith("wr-")
        assert entry["guardrail_p95_ms"] is not None
        assert len(entry["guardrail_samples_ms"]) == 20
        # OD-013 item 4: outcome keys are not nested inside scale.json
        for key in ("test", "target_met", "decision_ref", "measurement_valid"):
            assert key not in data, f"outcome key {key} nested in scale.json"
    p95_data = json.loads((RESULTS_DIR / "scale_p95.json").read_text(encoding="utf-8"))
    assert p95_data["test"] == "T-025-p95"
    assert set(("test", "measured", "target", "target_met", "decision_ref")) <= set(p95_data)
    assert p95_data["decision_ref"] is None
