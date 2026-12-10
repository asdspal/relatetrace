import json
import os
import subprocess
import sys

from test_store_preflight import minimal_span, write_doc

FIXTURE = "fixtures/synthetic_runs.otlp.json"


def env_for(relate_server):
    env = os.environ.copy()
    env["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    env["RELATE_AUTH"] = relate_server.auth
    env["PATH"] = os.environ.get("PATH", "")
    return env


def run_cli(relate_server, *args):
    return subprocess.run(
        [sys.executable, "-m", "relatetrace", *args],
        capture_output=True,
        text=True,
        env=env_for(relate_server),
        timeout=30,
        check=False,
    )


def test_ingest_summary_table_populated(relate_server):
    result = run_cli(relate_server, "ingest", FIXTURE)
    assert result.returncode == 0, result.stderr + result.stdout
    out = result.stdout
    assert "runs written" in out and "9" in out
    assert "spans written" in out and "22" in out
    assert "claims" in out and "2" in out
    assert "constraints" in out and "2" in out
    assert "payloads" in out and "24" in out and "unique blobs 12" in out
    assert "dedup ratio" in out and "2.0" in out
    assert "bytes saved 51 percent" in out
    assert "370 raw bytes" in out and "181 unique bytes" in out
    assert "transactions" in out and "9 written" in out and "0 exhausted" in out
    assert "retry budget 20" in out


def test_ingest_summary_json_matches_table_numbers(relate_server):
    result = run_cli(relate_server, "ingest", FIXTURE, "--format", "json")
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["runs_written"] == 9
    assert data["spans_written"] == 22
    assert data["claims"] == 2
    assert data["constraints"] == 2
    assert data["payloads"] == 24
    assert data["unique_blobs"] == 12
    assert data["dedup_ratio"] == 2.0
    assert data["bytes_saved_percent"] == 51
    assert data["raw_bytes"] == 370
    assert data["unique_bytes"] == 181
    assert data["transactions_written"] == 9
    assert data["transactions_exhausted"] == 0


def test_rule_failure_prints_rejection_and_writes_nothing(relate_server, tmp_path):
    bad = minimal_span(run="r-reject")
    bad["attributes"] = [
        a for a in bad["attributes"] if a["key"] != "relate.run.id"
    ]
    path = write_doc(tmp_path, "bad.json", [bad])
    result = run_cli(relate_server, "ingest", str(path))
    assert result.returncode == 1
    out = result.stdout + result.stderr
    assert "rejected:" in out
    assert "relate.run.id" in out
    assert "r-reject-s1" in out or "span" in out
    assert "runs written 0" in out
    assert "No write was made" in out


def test_existing_run_prints_refusal_and_exit_1(relate_server, tmp_path):
    path = write_doc(tmp_path, "one.json", [minimal_span(run="r-dup")])
    first = run_cli(relate_server, "ingest", str(path))
    assert first.returncode == 0, first.stderr
    second = run_cli(relate_server, "ingest", str(path))
    assert second.returncode == 1
    out = second.stdout + second.stderr
    assert "refused: run r-dup already in the store" in out
    assert "No run was written" in out
