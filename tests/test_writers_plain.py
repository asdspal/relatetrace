"""Plain arm: three writers, 50 transactions each, budget 20."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.store import driver
from relatetrace.writers import write_arm

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("plainarm") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    try:
        yield server
    finally:
        server.stop()


def test_plain_arm_150_of_150(served):
    bolt_driver = driver()
    arm = write_arm(bolt_driver, writers=3, txs=50, budget=20, hot=False, nonce="plaintest")
    total = arm["total"]
    print(f"total={total}")
    assert total["acknowledged"] == 150
    assert total["stored"] == 150
    assert total["exhausted"] == 0
    # stored equals acknowledged for each writer; run ids use the wr- prefix
    for row in arm["writers"]:
        assert re.fullmatch(r"wr-w\d+-\w+", row["run_id"]), row["run_id"]
        assert row["stored"] == row["acknowledged"], row
        assert row["exhausted"] == 0
    # span ids distinct
    span_ids = [sid for row in arm["writers"] for sid in row["span_ids"]]
    assert len(span_ids) == len(set(span_ids))
    # per-writer lines sum to totals
    for key in ("acknowledged", "stored", "retried", "exhausted"):
        assert sum(row[key] for row in arm["writers"]) == total[key]
    bolt_driver.close()
