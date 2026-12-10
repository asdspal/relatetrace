"""The motif command reads the store read-only beside a live writer."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
import relate
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.store import driver

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("readonly") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt_driver = driver()
    ingest_file(ROOT / "fixtures" / "synthetic_runs.otlp.json", bolt_driver)
    bolt_driver.close()
    try:
        yield server, str(store)
    finally:
        server.stop()


def _motifs(env, extra):
    return subprocess.run(
        [sys.executable, "-m", "relatetrace", "motifs", "--format", "json", *extra],
        capture_output=True,
        cwd=ROOT,
        env=env,
        timeout=60,
        check=False,
    )


def test_readonly_output_matches_writable_hash(served):
    _server, store = served
    env = dict(os.environ)
    writable = _motifs(env, [])
    readonly = _motifs(env, ["--store", store, "--read-only"])
    assert writable.returncode == 0, writable.stderr.decode()
    assert readonly.returncode == 0, readonly.stderr.decode()
    hash_writable = hashlib.sha256(writable.stdout).hexdigest()
    hash_readonly = hashlib.sha256(readonly.stdout).hexdigest()
    print(f"writable {hash_writable}")
    print(f"read-only {hash_readonly}")
    assert hash_writable == hash_readonly


def test_write_through_readonly_connection_refused(served):
    _server, store = served
    connection = relate.connect(store, read_only=True)
    try:
        with pytest.raises(Exception) as excinfo:
            connection.execute("CREATE (n:ShouldNotWrite {x: 1})")
            connection.commit()
        print(f"write refused: {excinfo.type.__name__}")
    finally:
        connection.close()


def test_readonly_open_of_missing_path_errors_and_creates_nothing(tmp_path):
    missing = tmp_path / "absent-store"
    env = dict(os.environ)
    result = _motifs(env, ["--store", str(missing), "--read-only"])
    assert result.returncode != 0
    assert not missing.exists()
