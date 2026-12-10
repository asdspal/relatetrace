"""R-106: lexical similarity over spans via the store's native vector index.

Investigative aid only - output is labeled approximate lexical similarity
(specs.md S6.3). Embedder is deterministic and local (embed.py).
"""
from .embed import DIMENSIONS, embed, span_text

INDEX_NAME = "relatetrace_span_embedding"


def embed_store(connection):
    """Compute embeddings for all spans and write them with the vector index.
    Idempotent: existing index is reused, embeddings rewritten deterministically."""
    rows = connection.execute(
        "MATCH (s:Span) RETURN s.span_id AS span_id, s.run_id AS run_id, "
        "s.name AS name, s.op AS op, s.tool_name AS tool_name, "
        "s.error_type AS error_type, s.kind AS kind"
    ).fetchall()
    try:
        assert DIMENSIONS == 256, "static DDL literal below pins 256"
        connection.execute(
            "CREATE VECTOR INDEX relatetrace_span_embedding FOR (s:Span) ON s.embedding "
            "OPTIONS {indexConfig: {`vector.dimensions`: 256, "
            "`vector.similarity_function`: 'cosine'}}"
        )
    except Exception as exc:
        if "AlreadyExists" not in str(exc) and "already exists" not in str(exc).lower():
            raise
    written = 0
    for row in rows:
        vector = embed(span_text(dict(row)))
        connection.execute(
            "MATCH (s:Span {span_id: $sid, run_id: $rid}) SET s.embedding = $v",
            {"sid": row["span_id"], "rid": row["run_id"], "v": vector},
        )
        written += 1
    return written


def similar_spans(connection, span_id, k=5):
    rows = connection.execute(
        "MATCH (s:Span {span_id: $sid}) RETURN s.embedding AS e, s.run_id AS run_id LIMIT 1",
        {"sid": span_id},
    ).fetchall()
    if not rows:
        raise ValueError(f"no span with span_id {span_id!r}")
    vector = rows[0]["e"]
    if vector is None:
        raise ValueError("span has no embedding; run `relatetrace embed` first")
    results = connection.execute(
        "CALL db.index.vector.queryNodes($idx, $k, $v) YIELD node, score "
        "RETURN node.span_id AS span_id, node.run_id AS run_id, node.name AS name, "
        "node.kind AS kind, node.error_type AS error_type, score",
        {"idx": INDEX_NAME, "k": k + 1, "v": vector},
    ).fetchall()
    out = [dict(row) for row in results if row["span_id"] != span_id]
    out.sort(key=lambda row: -row["score"])
    return out[:k]
