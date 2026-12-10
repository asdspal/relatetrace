"""M1, M3, and M4 per-run results against the fixture labels."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.motifs import run_m1_m3_m4
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "synthetic_runs.otlp.json"
with open(ROOT / "fixtures" / "synthetic_runs.labels.json", encoding="utf-8") as handle:
    LABELS = json.load(handle)
RUNS = sorted(LABELS)
MOTIFS = ["M1", "M3", "M4"]


@pytest.fixture(scope="module")
def ingested(tmp_path_factory):
    server = launch_relate(tmp_path_factory.mktemp("m134") / "store")
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(FIXTURE, bolt_driver)
    try:
        yield bolt_driver
    finally:
        bolt_driver.close()
        server.stop()


def test_labels_file_lists_nine_runs():
    assert len(LABELS) == 9


@pytest.mark.parametrize("motif", MOTIFS)
@pytest.mark.parametrize("run_id", RUNS)
def test_motif_matches_label(ingested, run_id, motif):
    results = run_m1_m3_m4(ingested, run_id)
    assert results[motif] == LABELS[run_id][motif], (
        f"{motif} on {run_id}: got {results[motif]}, label {LABELS[run_id][motif]}"
    )


def test_confusion_counts_are_tp1_fp0_tn8_fn0(ingested):
    for motif in MOTIFS:
        tp = fp = tn = fn = 0
        for run_id in RUNS:
            predicted = run_m1_m3_m4(ingested, run_id)[motif]
            truth = LABELS[run_id][motif]
            if predicted and truth:
                tp += 1
            elif predicted and not truth:
                fp += 1
            elif not predicted and truth:
                fn += 1
            else:
                tn += 1
        print(f"{motif} confusion TP={tp} FP={fp} TN={tn} FN={fn}")
        assert (tp, fp, tn, fn) == (1, 0, 8, 0)


def test_m3_derivations_for_positive_claim(ingested):
    results = run_m1_m3_m4(ingested, "run-m3-pos")
    assert "run-m3-pos-s00" in results["M3_derivations"]
