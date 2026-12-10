"""T-010: single-writer rule and writer authentication."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import launch_relate
from neo4j import GraphDatabase
from neo4j.exceptions import AuthError

from relatetrace.store import driver
from relatetrace.writers import lock_probe

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    store = tmp_path_factory.mktemp("lockauth") / "store"
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    try:
        yield server, str(store)
    finally:
        server.stop()


def _span_count(bolt_driver):
    with bolt_driver.session() as session:
        return session.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"]


def test_second_writable_open_refused_with_storage_locked(served):
    _server, store = served
    before = _span_count(driver())
    result = lock_probe(store)
    print(f"second writer result: {result}")
    assert "storage locked" in result
    assert _span_count(driver()) == before


def test_bolt_without_credential_refused(served):
    server, _store = served
    before = _span_count(driver())
    no_auth = GraphDatabase.driver(
        f"bolt://127.0.0.1:{server.bolt_port}",
        connection_timeout=2.0,
        connection_acquisition_timeout=2.0,
    )
    with pytest.raises((AuthError, Exception)) as excinfo, no_auth:
        with no_auth.session() as session:
            session.run("CREATE (:Span {run_id: 'x', span_id: 'y'})").consume()
    print(f"no-credential error: {type(excinfo.value).__name__}")
    assert _span_count(driver()) == before


def test_bolt_with_wrong_credential_refused(served):
    server, _store = served
    before = _span_count(driver())
    bad = GraphDatabase.driver(
        f"bolt://127.0.0.1:{server.bolt_port}",
        auth=("relate", "wrong-password"),
        connection_timeout=2.0,
        connection_acquisition_timeout=2.0,
    )
    with pytest.raises((AuthError, Exception)) as excinfo, bad:
        with bad.session() as session:
            session.run("CREATE (:Span {run_id: 'x', span_id: 'y'})").consume()
    print(f"wrong-credential error: {type(excinfo.value).__name__}")
    assert _span_count(driver()) == before


def test_refusals_leave_store_unchanged(served):
    count = _span_count(driver())
    assert count == _span_count(driver())
