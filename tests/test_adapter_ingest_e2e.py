"""End-to-end: openinference OTLP ingest through the write path."""
import json
import os

import pytest

neo4j = pytest.importorskip("neo4j")

from relatetrace.ingest import ingest_file
from relatetrace.store import driver


def connect(relate_server):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    return driver()


def _doc():
    return {"resourceSpans": [{"resource": {"attributes": [
        {"key": "service.name", "value": {"stringValue": "agent-sim"}}]},
        "scopeSpans": [{"scope": {}, "spans": [
            {"traceId": "ab" * 16, "spanId": "cc" * 8, "name": "agent-turn",
             "startTimeUnixNano": "1700000000000000000", "endTimeUnixNano": "1700000001000000000",
             "attributes": [
                 {"key": "openinference.span.kind", "value": {"stringValue": "LLM"}},
                 {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                 {"key": "llm.model_name", "value": {"stringValue": "local-stub"}}],
             "status": {"code": 1}},
            {"traceId": "ab" * 16, "spanId": "dd" * 8, "parentSpanId": "cc" * 8, "name": "tool-exec",
             "startTimeUnixNano": "1700000000200000000", "endTimeUnixNano": "1700000000800000000",
             "attributes": [
                 {"key": "openinference.span.kind", "value": {"stringValue": "TOOL"}},
                 {"key": "gen_ai.tool.name", "value": {"stringValue": "shell"}},
                 {"key": "gen_ai.tool.call.arguments", "value": {"stringValue": '{"cmd": "ls"}'}}],
             "status": {"code": 2}},
        ]}]}]}


def test_openinference_ingest_roundtrip(tmp_path, relate_server):
    bolt_driver = connect(relate_server)
    try:
        path = tmp_path / "trace.json"
        path.write_text(json.dumps(_doc()))
        stats = ingest_file(str(path), bolt_driver, adapter="otlp_openinference")
        assert stats["spans"] == 2
        assert stats["exhausted"] == 0

        with bolt_driver.session() as session:
            rows = session.run(
                "MATCH (s:Span) RETURN s.kind AS kind, s.status AS status, "
                "s.attrs AS attrs, s.run_id AS run_id ORDER BY s.started_ms"
            ).values()
        assert len(rows) == 2
        assert {row[0] for row in rows} == {"chat", "tool"}
        assert all(row[3] == "ab" * 16 for row in rows)
        llm_row = next(row for row in rows if row[0] == "chat")
        assert "llm.model_name" in (llm_row[2] or "")

        with bolt_driver.session() as session:
            child_edge = session.run(
                "MATCH (c:Span)-[:CHILD_OF]->(p:Span) RETURN count(*) AS n"
            ).single()["n"]
        assert child_edge == 1
    finally:
        bolt_driver.close()
