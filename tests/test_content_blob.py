import hashlib
import os

import pytest
from test_store_preflight import minimal_span, write_doc

from relatetrace.ingest import ingest_file
from relatetrace.otlp import validate_blob_hash
from relatetrace.store import driver

FIXTURE = "fixtures/synthetic_runs.otlp.json"


def connect(relate_server):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    return driver()


def expected_fixture_hashes():
    import json

    with open(FIXTURE, encoding="utf-8") as handle:
        doc = json.load(handle)
    payloads = []
    for resource in doc["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            for span in scope["spans"]:
                attrs = {a["key"]: a["value"].get("stringValue") for a in span["attributes"]}
                for key in ("gen_ai.tool.call.arguments", "gen_ai.tool.call.result"):
                    if attrs.get(key) is not None:
                        payloads.append(attrs[key])
    hashes = {hashlib.sha256(p.encode()).hexdigest() for p in payloads}
    return len(payloads), hashes


def test_blob_count_equals_distinct_hashes(relate_server):
    payload_count, hashes = expected_fixture_hashes()
    assert payload_count == 24
    assert len(hashes) == 12
    bolt_driver = connect(relate_server)
    try:
        ingest_file(FIXTURE, bolt_driver)
        with bolt_driver.session() as session:
            count = session.run("MATCH (b:ContentBlob) RETURN count(b) AS n").single()["n"]
            missing_run_id = session.run(
                "MATCH (b:ContentBlob) WHERE b.run_id IS NOT NULL RETURN count(b) AS n"
            ).single()["n"]
        assert count == len(hashes)
        assert missing_run_id == 0
        print(f"payloads={payload_count} distinct_blobs={count}")
    finally:
        bolt_driver.close()


def test_cross_run_payload_is_one_blob_with_two_run_scoped_edges(relate_server, tmp_path):
    shared_args = '{"shared": true}'
    spans = []
    for run in ("xa-run", "xb-run"):
        one = minimal_span(run=run, span_id=f"{run}-s1")
        one["attributes"].append(
            {"key": "gen_ai.tool.call.arguments", "value": {"stringValue": shared_args}}
        )
        spans.append(one)
    path = write_doc(tmp_path, "cross.json", spans)
    bolt_driver = connect(relate_server)
    try:
        ingest_file(path, bolt_driver)
        blob_hash = hashlib.sha256(shared_args.encode()).hexdigest()
        with bolt_driver.session() as session:
            blobs = session.run(
                "MATCH (b:ContentBlob {hash: $h}) RETURN count(b) AS n", h=blob_hash
            ).single()["n"]
            edges = list(
                session.run(
                    "MATCH (s:Span)-[r:READ_BLOB]->(b:ContentBlob {hash: $h}) "
                    "RETURN s.run_id AS run_id",
                    h=blob_hash,
                )
            )
        run_ids = sorted(row["run_id"] for row in edges)
        assert blobs == 1
        assert run_ids == ["xa-run", "xb-run"]
        print(f"cross_run_blobs={blobs} edges={len(edges)} runs={run_ids}")
    finally:
        bolt_driver.close()


def test_hash_guard_refuses_uppercase_and_nonhex():
    valid = hashlib.sha256(b"x").hexdigest()
    validate_blob_hash(valid)
    with pytest.raises(ValueError, match="hash"):
        validate_blob_hash(valid.upper())
    with pytest.raises(ValueError, match="hash"):
        validate_blob_hash("g" * 64)
    with pytest.raises(ValueError, match="hash"):
        validate_blob_hash(valid[:63])
