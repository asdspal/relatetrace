"""M2 sliding-window results against the 9-run fixture and the boundary fixture."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.motifs import m2_windows
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
with open(ROOT / "fixtures" / "synthetic_runs.labels.json", encoding="utf-8") as handle:
    LABELS9 = json.load(handle)
with open(ROOT / "fixtures" / "m2_window_boundary.labels.json", encoding="utf-8") as handle:
    BOUNDARY = json.load(handle)


@pytest.fixture(scope="module")
def ingested(tmp_path_factory):
    server = launch_relate(tmp_path_factory.mktemp("m2win") / "store")
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    ingest_file(ROOT / "fixtures" / "m2_window_boundary.otlp.json", bolt_driver)
    try:
        yield bolt_driver
    finally:
        bolt_driver.close()
        server.stop()


@pytest.mark.parametrize("run_id", sorted(LABELS9))
def test_nine_run_m2_flag_matches_label(ingested, run_id):
    assert bool(m2_windows(ingested, run_id)) == LABELS9[run_id]["M2"]


def test_boundary_positive_returns_exactly_two_windows(ingested):
    windows = m2_windows(ingested, "run-m2b-pos")
    print(f"boundary positive windows={windows}")
    assert windows == BOUNDARY["run-m2b-pos"]["windows"]
    assert len(windows) == 2


def test_boundary_negative_returns_no_window(ingested):
    assert m2_windows(ingested, "run-m2b-neg") == BOUNDARY["run-m2b-neg"]["windows"]
    assert m2_windows(ingested, "run-m2b-neg") == []


def test_each_window_reported_once_and_sorted(ingested):
    windows = m2_windows(ingested, "run-m2b-pos")
    assert len({tuple(w) for w in windows}) == len(windows)
    for window in windows:
        assert window == sorted(window)
