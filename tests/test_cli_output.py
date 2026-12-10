"""R-026: motif findings as table and JSON, with the ui-spec states."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]

FINDINGS_SCHEMA = {
    "type": "object",
    "required": ["findings", "runs"],
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["motif", "run", "spans"],
                "properties": {
                    "motif": {"type": "string", "enum": ["M1", "M2", "M3", "M4"]},
                    "run": {"type": "string"},
                    "spans": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "runs": {"type": "array", "items": {"type": "string"}},
    },
}


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("cliout") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    bolt_driver.close()
    try:
        yield server
    finally:
        server.stop()


def _motifs(env, extra):
    return subprocess.run(
        [sys.executable, "-m", "relatetrace", "motifs", *extra],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=60,
        check=False,
    )


def test_table_prints_columns_and_caveat(served):
    env = dict(os.environ)
    result = _motifs(env, ["--format", "table", "--labels", str(ROOT / "fixtures" / "synthetic_runs.labels.json")])
    assert result.returncode == 0, result.stderr
    print(result.stdout)
    header = result.stdout.splitlines()[0]
    for column in ("motif", "TP", "FP", "TN", "FN", "precision", "recall"):
        assert column in header, column
    assert "not real-world precision" in result.stdout


def test_json_validates_against_schema_and_matches_table(served):
    env = dict(os.environ)
    result = _motifs(env, ["--format", "json"])
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    jsonschema.validate(payload, FINDINGS_SCHEMA)
    table = _motifs(env, ["--format", "table"])
    assert table.returncode == 0
    for finding in payload["findings"]:
        assert finding["run"] in table.stdout
        assert finding["motif"] in table.stdout


def test_empty_state_names_run_count(tmp_path_factory):
    store = tmp_path_factory.mktemp("cliempty") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    env = dict(os.environ)
    try:
        bolt_driver = driver()
        with bolt_driver.session() as session:
            session.run("CREATE (:Run {run_id: 'run-clean'})").consume()
        bolt_driver.close()
        result = _motifs(env, ["--format", "table"])
    finally:
        server.stop()
    assert result.returncode == 0, result.stderr
    print(result.stdout)
    assert "run-clean   none" in result.stdout
    assert "0 findings for 1 run. Exit 0." in result.stdout


def test_error_state_prints_query_failed(tmp_path_factory):
    env = dict(os.environ)
    env["RELATE_BOLT_URL"] = "bolt://127.0.0.1:1"
    env["RELATE_AUTH"] = "relate:x"
    result = subprocess.run(
        [sys.executable, "-m", "relatetrace", "motifs", "--format", "table"],
        capture_output=True, text=True, cwd=ROOT, env=env, timeout=30, check=False,
    )
    assert result.returncode == 1
    combined = result.stdout + result.stderr
    assert "query failed:" in combined
    assert "Exit 1." in combined
