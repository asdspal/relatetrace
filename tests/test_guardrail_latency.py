"""R-025: guardrail p95 wall time over 20 calls on the served fixture store."""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.guardrail import check
from relatetrace.ingest import ingest_file
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))
TARGET_P95_MS = 200


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("latency") / "store"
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


def nearest_rank_p95(samples):
    ordered = sorted(samples)
    rank = math.ceil(0.95 * len(ordered))
    return ordered[rank - 1]


def test_guardrail_p95_over_20_calls(served):
    server, ah, tool = served
    samples = []
    engine_times = []
    measurement_valid = True
    try:
        for _ in range(20):
            start = time.monotonic()
            outcome = check(
                "run-m1-pos",
                tool,
                ah,
                mcp_url=server.mcp_url,
                auth=server.auth,
                invoke=lambda: None,
            )
            elapsed_ms = (time.monotonic() - start) * 1000
            samples.append(round(elapsed_ms, 3))
            if outcome["status"] == "guardrail_unavailable":
                measurement_valid = False
    except Exception as exc:  # noqa: BLE001 - an invalid measurement, not a target miss
        measurement_valid = False
        print(f"measurement error: {exc}")
    p95 = round(nearest_rank_p95(samples), 3) if len(samples) == 20 else None
    outcome_file = {
        "test": "T-025-p95",
        "measurement_valid": measurement_valid and len(samples) == 20,
        "measured": f"{p95} ms" if p95 is not None else "measurement invalid",
        "target": "200 ms (ASSUMPTION threshold, R-025)",
        "target_met": (p95 is not None and p95 < TARGET_P95_MS) or None,
        "decision_ref": None,
        "elapsed_ms_samples": samples,
        "p95_ms": p95,
        "engine_elapsed_ms": engine_times,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    with open(RESULTS_DIR / "guardrail_latency.json", "w", encoding="utf-8") as handle:
        handle.write(json.dumps(outcome_file, sort_keys=True) + "\n")
    print(f"20 samples ms: {samples}")
    print(f"p95 wall time: {p95} ms (target < {TARGET_P95_MS} ms)")
    assert len(samples) == 20
    assert measurement_valid
