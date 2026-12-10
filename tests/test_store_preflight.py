import json
import os
import time

import pytest

from relatetrace.ingest import ingest_file
from relatetrace.store import driver


class CountingSession:
    def __init__(self, session, counter):
        self.session = session
        self.counter = counter

    def __enter__(self):
        self.session.__enter__()
        return self

    def __exit__(self, exc_type, exc, tb):
        return self.session.__exit__(exc_type, exc, tb)

    def run(self, *args, **kwargs):
        return self.session.run(*args, **kwargs)

    def begin_transaction(self, *args, **kwargs):
        self.counter["count"] += 1
        return self.session.begin_transaction(*args, **kwargs)


class CountingDriver:
    def __init__(self, delegate):
        self.delegate = delegate
        self.counter = {"count": 0}

    def session(self):
        return CountingSession(self.delegate.session(), self.counter)

    def close(self):
        self.delegate.close()


def write_doc(tmp_path, name, spans):
    path = tmp_path / name
    path.write_text(
        json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}),
        encoding="utf-8",
    )
    return path


def minimal_span(run="r-preflight", span_id="s1", start="1000000000000"):
    return {
        "traceId": run,
        "spanId": span_id,
        "parentSpanId": "",
        "name": "agent turn",
        "kind": 1,
        "startTimeUnixNano": start,
        "endTimeUnixNano": "1000100000000",
        "attributes": [
            {"key": "gen_ai.operation.name", "value": {"stringValue": "agent"}},
            {"key": "gen_ai.agent.name", "value": {"stringValue": "agent"}},
            {"key": "relate.span.kind", "value": {"stringValue": "agent"}},
            {"key": "relate.run.id", "value": {"stringValue": run}},
        ],
        "status": {"code": 1},
        "events": [],
    }


def connect(relate_server):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    return driver()


def counts(bolt_driver):
    with bolt_driver.session() as session:
        runs = session.run("MATCH (r:Run) RETURN count(r) AS n").single()["n"]
        spans = session.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"]
    return runs, spans


def test_existing_run_refuses_whole_file_and_names_every_existing_run(relate_server, tmp_path):
    bolt_driver = connect(relate_server)
    try:
        path = write_doc(tmp_path, "one.json", [minimal_span()])
        ingest_file(path, bolt_driver)
        before = counts(bolt_driver)
        with pytest.raises(ValueError, match="r-preflight"):
            ingest_file(path, bolt_driver)
        assert counts(bolt_driver) == before
    finally:
        bolt_driver.close()


def test_malformed_file_is_rejected_before_any_write(relate_server, tmp_path):
    bolt_driver = connect(relate_server)
    try:
        bad = minimal_span(run="r-malformed")
        del bad["startTimeUnixNano"]
        path = write_doc(tmp_path, "bad.json", [bad])
        before = counts(bolt_driver)
        with pytest.raises(ValueError, match="startTimeUnixNano"):
            ingest_file(path, bolt_driver)
        assert counts(bolt_driver) == before
    finally:
        bolt_driver.close()


def test_fixture_writes_one_transaction_per_run(relate_server):
    bolt_driver = CountingDriver(connect(relate_server))
    try:
        started = time.monotonic()
        ingest_file("fixtures/synthetic_runs.otlp.json", bolt_driver)
        elapsed = time.monotonic() - started
        assert counts(bolt_driver) == (9, 22)
        assert bolt_driver.counter["count"] == 9
        print(f"transactions={bolt_driver.counter['count']} wall_time_s={elapsed:.3f}")
    finally:
        bolt_driver.close()
