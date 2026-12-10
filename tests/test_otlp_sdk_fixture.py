"""IM1.2/IM1.4: the SDK-generated OTLP fixture ingests, motifs run,
findings are deterministic (specs.md S2, success criterion 1)."""
import json
import os

import pytest

neo4j = pytest.importorskip("neo4j")

from relatetrace.ingest import ingest_file
from relatetrace.store import driver

FIXTURE = "tests/fixtures/otlp/sdk_generated.otlp.json"


def connect(relate_server):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    return driver()


def test_sdk_fixture_is_real_otlp_envelope():
    with open(FIXTURE) as fh:
        doc = json.load(fh)
    span = doc["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert len(span["traceId"]) == 32 and len(span["spanId"]) == 16
    # enum-name status serialization is the genuine OTLP/JSON shape marker
    statuses = [
        s.get("status", {}).get("code")
        for rs in doc["resourceSpans"] for ss in rs["scopeSpans"] for s in ss["spans"]
    ]
    assert "STATUS_CODE_ERROR" in statuses


def test_sdk_fixture_ingests_end_to_end(relate_server):
    bolt_driver = connect(relate_server)
    try:
        stats = ingest_file(FIXTURE, bolt_driver, adapter="otlp_openinference")
        assert stats["spans"] == 8
        assert stats["runs"] == 2
        assert stats["exhausted"] == 0
        with bolt_driver.session() as session:
            errors = session.run(
                "MATCH (s:Span) WHERE s.status = 'ERROR' "
                "RETURN s.error_type AS et, s.tool_name AS tn"
            ).values()
        assert len(errors) == 2
        assert all(row[0] == "FileNotFoundError" for row in errors)
        with bolt_driver.session() as session:
            hierarchy = session.run(
                "MATCH (c:Span)-[:CHILD_OF]->(p:Span) RETURN count(*) AS n"
            ).single()["n"]
        assert hierarchy > 0
    finally:
        bolt_driver.close()


def test_motifs_run_over_real_traces_deterministically(relate_server):
    """Motif queries execute over ingested real OTLP; two runs produce
    byte-identical findings. Claim-dependent motifs structurally cannot
    fire on pure OTLP (specs S2.3) - absence is expected, not a defect."""
    from relatetrace.motifs import scan_findings
    bolt_driver = connect(relate_server)
    try:
        ingest_file(FIXTURE, bolt_driver, adapter="otlp_openinference")
        with bolt_driver.session() as session:
            run_ids = [row[0] for row in session.run(
                "MATCH (r:Run) RETURN r.run_id AS rid").values()]

        def collect():
            findings = []
            for run_id in sorted(run_ids):
                findings.extend(scan_findings(bolt_driver, run_id))
            return findings

        first, second = collect(), collect()
        assert json.dumps(first, sort_keys=True, default=str) == \
            json.dumps(second, sort_keys=True, default=str)
    finally:
        bolt_driver.close()
