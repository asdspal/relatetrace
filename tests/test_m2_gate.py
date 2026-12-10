"""M2 gate: T-018 to T-023 in one session on one served store."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.confusion import confusion
from relatetrace.ingest import ingest_file
from relatetrace.motifs import m2_windows, run_m1_m3_m4
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]
with open(ROOT / "fixtures" / "synthetic_runs.labels.json", encoding="utf-8") as handle:
    LABELS9 = json.load(handle)
with open(ROOT / "fixtures" / "m2_window_boundary.labels.json", encoding="utf-8") as handle:
    BOUNDARY = json.load(handle)

PASSED = []


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    server = launch_relate(tmp_path_factory.mktemp("m2gate") / "store")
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


def test_t018_m1_m3_m4_match_labels(gate):
    for run_id in sorted(LABELS9):
        result = run_m1_m3_m4(gate, run_id)
        for motif in ("M1", "M3", "M4"):
            assert result[motif] == LABELS9[run_id][motif], (run_id, motif)
    PASSED.append("T-018")


def test_t019_m2_windows_match_labels(gate):
    for run_id in sorted(LABELS9):
        assert bool(m2_windows(gate, run_id)) == LABELS9[run_id]["M2"], run_id
    PASSED.append("T-019")


def test_t020_boundary_windows_exact(gate):
    assert m2_windows(gate, "run-m2b-pos") == BOUNDARY["run-m2b-pos"]["windows"]
    assert m2_windows(gate, "run-m2b-neg") == BOUNDARY["run-m2b-neg"]["windows"]
    PASSED.append("T-020")


def test_t021_confusion_counts(gate):
    findings = {}
    for run_id in sorted(LABELS9):
        row = run_m1_m3_m4(gate, run_id)
        row["M2"] = bool(m2_windows(gate, run_id))
        findings[run_id] = row
    table = confusion(findings, LABELS9)
    for motif, row in table.items():
        assert (row["tp"], row["fp"], row["tn"], row["fn"]) == (1, 0, 8, 0), motif
    PASSED.append("T-021")
    PASSED.append("T-022")


def test_t023_deterministic_output(gate):
    env = dict(os.environ)
    hashes = []
    for _ in range(3):
        result = subprocess.run(
            [sys.executable, "-m", "relatetrace", "motifs", "--format", "json"],
            capture_output=True,
            cwd=ROOT,
            env=env,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stderr.decode()
        hashes.append(hashlib.sha256(result.stdout).hexdigest())
    assert hashes[0] == hashes[1] == hashes[2]
    PASSED.append("T-023")


def test_gate_covers_t018_to_t023():
    for t_id in ("T-018", "T-019", "T-020", "T-021", "T-022", "T-023"):
        assert t_id in PASSED, f"{t_id} not covered"
        print(f"{t_id} passed")
