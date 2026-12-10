"""IM3: bulk ingest - differential equivalence, refusal behavior, timing."""
import os
import time

import pytest

relate = pytest.importorskip("relate")

from relatetrace.bulk import BulkImportError, bulk_ingest

FIXTURE = "fixtures/synthetic_runs.otlp.json"
OTLP_FIXTURE = "tests/fixtures/otlp/sdk_generated.otlp.json"

COUNTS = {
    "spans": "MATCH (s:Span) RETURN count(*) AS n",
    "runs": "MATCH (r:Run) RETURN count(*) AS n",
    "claims": "MATCH (c:Claim) RETURN count(*) AS n",
    "constraints": "MATCH (k:Constraint) RETURN count(*) AS n",
    "child_of": "MATCH ()-[e:CHILD_OF]->() RETURN count(*) AS n",
    "followed_by": "MATCH ()-[e:FOLLOWED_BY]->() RETURN count(*) AS n",
    "emitted_by": "MATCH ()-[e:EMITTED_BY]->() RETURN count(*) AS n",
    "derived_from": "MATCH ()-[e:DERIVED_FROM]->() RETURN count(*) AS n",
    "carries": "MATCH ()-[e:CARRIES_CONSTRAINT]->() RETURN count(*) AS n",
}


def _counts(path):
    connection = relate.connect(str(path), read_only=True)
    try:
        return {key: connection.execute(q).fetchall()[0]["n"] for key, q in COUNTS.items()}
    finally:
        connection.close()


def test_bulk_matches_committed_store_shape(tmp_path):
    out = tmp_path / "bulk-store"
    summary = bulk_ingest(FIXTURE, out)
    assert summary["spans"] == 22 and summary["runs"] == 9
    bulk_counts = _counts(out)
    committed_counts = _counts("store/relatetrace")
    assert bulk_counts == committed_counts


def test_bulk_property_typing_and_values(tmp_path):
    out = tmp_path / "bulk-store"
    bulk_ingest(FIXTURE, out)
    connection = relate.connect(str(out), read_only=True)
    try:
        row = connection.execute(
            "MATCH (s:Span) RETURN s.started_ms AS t, s.kind AS k LIMIT 1"
        ).fetchall()[0]
        assert isinstance(row["t"], int)
        # args/result inline in bulk stores (documented shape difference)
        inline = connection.execute(
            "MATCH (s:Span) WHERE s.args IS NOT NULL RETURN count(*) AS n"
        ).fetchall()[0]["n"]
        assert inline > 0
    finally:
        connection.close()


def test_bulk_refuses_existing_store(tmp_path):
    out = tmp_path / "bulk-store"
    bulk_ingest(FIXTURE, out)
    with pytest.raises(BulkImportError, match="path exists"):
        bulk_ingest(FIXTURE, out)


def test_bulk_openinference_adapter(tmp_path):
    out = tmp_path / "bulk-otlp"
    summary = bulk_ingest(OTLP_FIXTURE, out, adapter="otlp_openinference")
    assert summary["spans"] == 8 and summary["runs"] == 2
    assert summary["claims"] == 0  # specs S2.3: no claims in pure OTLP


def test_bulk_timing_measurement(tmp_path):
    """Honest measurement at fixture scale; not a scale claim."""
    out = tmp_path / "timed"
    start = time.monotonic()
    bulk_ingest(FIXTURE, out)
    elapsed = time.monotonic() - start
    results_dir = os.environ.get("RELATETRACE_RESULTS_DIR", str(tmp_path))
    os.makedirs(results_dir, exist_ok=True)
    import json
    with open(os.path.join(results_dir, "bulk_import.json"), "w") as fh:
        json.dump({
            "measurement": "bulk import wall time, 22-span fixture, includes parse+csv+relate import",
            "elapsed_s": round(elapsed, 3),
            "note": "fixture scale only; no scale claim is made or implied",
        }, fh, indent=1)
    assert elapsed < 30  # sanity bound, not a target
