"""T-003: read-only open and reopen checks."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.store import driver, open_read_only
from relatetrace.writers import lock_probe

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("reopen") / "store"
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


def test_readonly_count_returns_22_through_binding(served):
    _server, store = served
    connection = open_read_only(store)
    try:
        rows = connection.execute("MATCH (s:Span) RETURN count(s) AS n").fetchall()
        assert rows[0]["n"] == 22
    finally:
        connection.close()


def test_writable_open_in_child_refused_with_storage_locked(served):
    _server, store = served
    result = lock_probe(store)
    assert "storage locked" in result


def test_readonly_open_of_missing_path_errors_and_creates_nothing(tmp_path):
    missing = tmp_path / "absent"
    with pytest.raises(Exception) as excinfo:
        open_read_only(missing)
    print(f"missing-path error: {excinfo.type.__name__}: {str(excinfo.value)[:120]}")
    assert not missing.exists()


def test_readonly_count_matches_bolt_count(served):
    _server, store = served
    bolt_driver = driver()
    with bolt_driver.session() as session:
        bolt_count = session.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"]
    bolt_driver.close()
    connection = open_read_only(store)
    try:
        binding_count = connection.execute("MATCH (s:Span) RETURN count(s) AS n").fetchall()[0]["n"]
    finally:
        connection.close()
    assert bolt_count == 22
    assert binding_count == bolt_count
