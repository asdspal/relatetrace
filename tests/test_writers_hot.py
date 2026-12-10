"""Hot-counter arms at budget 5 and budget 20."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.store import driver
from relatetrace.writers import write_arm

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("hotarm") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    try:
        yield server
    finally:
        server.stop()


def test_hot_budget_5_exhausted_reporting(served):
    bolt_driver = driver()
    arm = write_arm(bolt_driver, writers=3, txs=50, budget=5, hot=True, nonce="hot5test")
    bolt_driver.close()
    total = arm["total"]
    print(f"budget-5 arm total={total}")
    # every exhausted transaction is named with writer, run id, and index
    listed = [entry for row in arm["writers"] for entry in row["exhausted_list"]]
    assert len(listed) == total["exhausted"]
    for entry in listed:
        assert entry["writer"].startswith("w")
        assert entry["run_id"].startswith("wr-")
        assert isinstance(entry["index"], int)
    # stored still equals acknowledged for each writer
    for row in arm["writers"]:
        assert row["stored"] == row["acknowledged"], row


def test_hot_budget_20_zero_exhausted(served):
    bolt_driver = driver()
    arm = write_arm(bolt_driver, writers=3, txs=50, budget=20, hot=True, nonce="hot20test")
    bolt_driver.close()
    total = arm["total"]
    print(f"budget-20 arm total={total}")
    assert total["acknowledged"] == 150
    assert total["stored"] == 150
    assert total["exhausted"] == 0
    for row in arm["writers"]:
        assert row["stored"] == row["acknowledged"], row


def test_cli_exits_1_and_lists_exhausted_at_budget_5(served):
    env = dict(os.environ)
    result = subprocess.run(
        [sys.executable, "-m", "relatetrace", "writers", "--writers", "3", "--txs", "50",
         "--budget", "5", "--hot"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=300,
        check=False,
    )
    print(result.stdout[-1200:])
    exhausted_lines = [line for line in result.stdout.splitlines() if line.startswith("exhausted: writer")]
    count_in_table = 0
    for line in result.stdout.splitlines():
        if line.startswith("total"):
            count_in_table = int(line.split()[-1])
    assert len(exhausted_lines) == count_in_table
    if count_in_table > 0:
        assert result.returncode == 1
    else:
        assert result.returncode == 0
