"""IM5/R-106: vector similarity end-to-end on a scratch store."""
import json
import os
import shutil

import pytest

relate = pytest.importorskip("relate")

from relatetrace.embed import embed, span_text
from relatetrace.ingest import ingest_file
from relatetrace.similar import embed_store, similar_spans
from relatetrace.store import driver

FIXTURE = "tests/fixtures/otlp/sdk_generated.otlp.json"


def test_embedder_is_deterministic_and_quantized():
    a = embed("shell execute grep TODO")
    assert a == embed("shell execute grep TODO")
    assert len(a) == 256
    assert all(v * 1024 == round(v * 1024) for v in a)
    assert embed("read file") != a


def _scratch_store(tmp_path, relate_server):
    """Ingest the SDK fixture into a bolt-visible store, then reopen embedded."""
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    bolt = driver()
    try:
        ingest_file(FIXTURE, bolt, adapter="otlp_openinference")
    finally:
        bolt.close()
    # the serve holds the store's single-writer lock; stop it before the
    # embedded open (M3.1 single-writer rule)
    relate_server.stop()
    return relate_server.store


def test_embed_and_similar_end_to_end(tmp_path, relate_server):
    db_path = _scratch_store(tmp_path, relate_server)
    connection = relate.connect(str(db_path))
    try:
        written = embed_store(connection)
        assert written == 8
        rows = connection.execute(
            "MATCH (s:Span) WHERE s.embedding IS NOT NULL RETURN count(*) AS n"
        ).fetchall()
        assert rows[0]["n"] == 8
    finally:
        connection.close()

    read = relate.connect(str(db_path), read_only=True)
    try:
        some_span = "x"
        spans = read.execute("MATCH (s:Span) RETURN s.span_id AS sid LIMIT 1").fetchall()
        some_span = spans[0]["sid"]
        results = similar_spans(read, some_span, k=3)
        assert 1 <= len(results) <= 3
        assert all(r["span_id"] != some_span for r in results)
        assert all(0.0 <= r["score"] <= 1.0 for r in results)
        # determinism: same query twice, same ordering
        again = similar_spans(read, some_span, k=3)
        assert [r["span_id"] for r in results] == [r["span_id"] for r in again]
    finally:
        read.close()


def test_embed_is_idempotent(tmp_path, relate_server):
    db_path = _scratch_store(tmp_path, relate_server)
    connection = relate.connect(str(db_path))
    try:
        embed_store(connection)
        embed_store(connection)  # second run: no index-already-exists failure
    finally:
        connection.close()


def test_similar_rejects_unembedded_span(tmp_path, relate_server):
    db_path = _scratch_store(tmp_path, relate_server)
    read = relate.connect(str(db_path), read_only=True)
    try:
        with pytest.raises(ValueError, match="no embedding"):
            spans = read.execute("MATCH (s:Span) RETURN s.span_id AS sid LIMIT 1").fetchall()
            similar_spans(read, spans[0]["sid"])
    finally:
        read.close()
