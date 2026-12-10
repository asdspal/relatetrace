import json
import os

import oracle_pairs

from relatetrace.ingest import ingest_file
from relatetrace.store import driver
from test_store_preflight import minimal_span, write_doc

FIXTURE = "fixtures/synthetic_runs.otlp.json"


def connect(relate_server):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    return driver()


def test_stored_pairs_and_properties_match_oracle(relate_server):
    bolt_driver = connect(relate_server)
    try:
        ingest_file(FIXTURE, bolt_driver)
        expected_child, expected_followed, expected_properties = oracle_pairs.expected_pairs(FIXTURE)
        with bolt_driver.session() as session:
            child = {
                (row["child"], row["parent"])
                for row in session.run(
                    "MATCH (c:Span)-[:CHILD_OF]->(p:Span) "
                    "RETURN c.span_id AS child, p.span_id AS parent"
                )
            }
            followed = {
                (row["left"], row["right"])
                for row in session.run(
                    "MATCH (a:Span)-[:FOLLOWED_BY]->(b:Span) "
                    "RETURN a.span_id AS left, b.span_id AS right"
                )
            }
            rows = list(
                session.run(
                    "MATCH (s:Span) RETURN s.span_id AS span_id, s.run_id AS run_id, "
                    "s.seq AS seq, s.started_ms AS started_ms, s.tool_name AS tool_name"
                )
            )
        assert child == set(expected_child)
        assert followed == set(expected_followed)
        assert len(child) == 1
        assert len(followed) == 13
        mismatches = []
        for row in rows:
            expected = expected_properties[row["span_id"]]
            for field in ("span_id", "run_id", "seq", "started_ms", "tool_name"):
                if row[field] != expected.get(field):
                    mismatches.append((row["span_id"], field, row[field], expected.get(field)))
        print(f"property_mismatches={len(mismatches)}")
        assert mismatches == []
    finally:
        bolt_driver.close()


def test_repeated_span_ids_in_two_runs_have_no_cross_run_edge(relate_server, tmp_path):
    spans = []
    for run in ("repeat-a", "repeat-b"):
        first = minimal_span(run=run, span_id="same-1", start="1000000000000")
        second = minimal_span(run=run, span_id="same-2", start="1000000000001")
        spans.extend([first, second])
    path = write_doc(tmp_path, "repeated.json", spans)
    bolt_driver = connect(relate_server)
    try:
        ingest_file(path, bolt_driver)
        with bolt_driver.session() as session:
            nodes = session.run(
                "MATCH (s:Span {span_id: 'same-1'}) RETURN count(s) AS n"
            ).single()["n"]
            cross = session.run(
                "MATCH (a:Span)-[:FOLLOWED_BY]->(b:Span) WHERE a.run_id <> b.run_id "
                "RETURN count(*) AS n"
            ).single()["n"]
            inside = session.run(
                "MATCH (a:Span)-[:FOLLOWED_BY]->(b:Span) RETURN count(*) AS n"
            ).single()["n"]
        assert nodes == 2
        assert cross == 0
        assert inside == 2
    finally:
        bolt_driver.close()
