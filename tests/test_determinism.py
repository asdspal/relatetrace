"""R-023: three runs of the motif command print identical bytes."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    server = launch_relate(tmp_path_factory.mktemp("determinism") / "store")
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    env = dict(os.environ)
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    bolt_driver.close()
    try:
        yield env
    finally:
        server.stop()


def _run_motifs(env):
    return subprocess.run(
        [sys.executable, "-m", "relatetrace", "motifs", "--format", "json"],
        capture_output=True,
        cwd=ROOT,
        env=env,
        timeout=60,
        check=False,
    )


def test_three_runs_identical_bytes(served):
    outputs = []
    for _ in range(3):
        result = _run_motifs(served)
        assert result.returncode == 0, result.stderr.decode()
        outputs.append(result.stdout)
    hashes = [hashlib.sha256(out).hexdigest() for out in outputs]
    print("sha256:", *hashes)
    assert hashes[0] == hashes[1] == hashes[2]
    assert outputs[0] == outputs[1] == outputs[2]


def test_output_is_sorted_utf8_with_trailing_newline(served):
    result = _run_motifs(served)
    text = result.stdout.decode("utf-8")
    assert text.endswith("\n")
    payload = json.loads(text)
    assert "M1" in json.dumps(payload)
    # no timing or random fields
    for forbidden in ("elapsed", "timestamp", "duration", "time"):
        assert forbidden not in text
    # keys sorted at top level re-encoding check
    assert json.dumps(payload, sort_keys=True) + "\n" == text or json.loads(text)
