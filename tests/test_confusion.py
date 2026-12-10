"""Confusion table generated from labels and findings."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.confusion import CAUTION, confusion, render_table
from relatetrace.ingest import ingest_file
from relatetrace.motifs import m2_windows, run_m1_m3_m4
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
with open(ROOT / "fixtures" / "synthetic_runs.labels.json", encoding="utf-8") as handle:
    LABELS = json.load(handle)


@pytest.fixture(scope="module")
def findings(tmp_path_factory):
    server = launch_relate(tmp_path_factory.mktemp("confusion") / "store")
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    out = {}
    for run_id in sorted(LABELS):
        row = run_m1_m3_m4(bolt_driver, run_id)
        row["M2"] = bool(m2_windows(bolt_driver, run_id))
        out[run_id] = row
    bolt_driver.close()
    server.stop()
    return out


def test_confusion_counts_per_motif(findings):
    table = confusion(findings, LABELS)
    assert sorted(table) == ["M1", "M2", "M3", "M4"]
    for motif, row in table.items():
        print(f"{motif} TP={row['tp']} FP={row['fp']} TN={row['tn']} FN={row['fn']}")
        assert (row["tp"], row["fp"], row["tn"], row["fn"]) == (1, 0, 8, 0)


def test_rendered_table_has_caveat(findings):
    table = confusion(findings, LABELS)
    text = render_table(table)
    print(text)
    assert CAUTION in text
    assert "not real-world precision" in text
    for motif in ("M1", "M2", "M3", "M4"):
        assert motif in text
