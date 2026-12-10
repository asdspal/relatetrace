"""OTLP file ingest through one Relate serve writer."""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from itertools import pairwise

from .otlp import parse_otlp, validate_blob_hash


class RunExistsError(ValueError):
    def __init__(self, run_ids):
        self.run_ids = sorted(run_ids)
        super().__init__(
            "run already exists, refusing whole file: " + ", ".join(self.run_ids)
        )
from .store import existing_run_ids, init_schema
from .writers import write_transaction_with_retry


def _properties(row):
    return {key: value for key, value in row.items() if value is not None}


INGEST_RETRY_BUDGET = 20


class IngestExhaustedError(RuntimeError):
    def __init__(self, run_id, attempts):
        self.run_id = run_id
        self.attempts = attempts
        super().__init__(f"run {run_id} not written after {attempts} attempts")


def ingest_file(path, bolt_driver, adapter=None):
    from .adapters import adapt, detect
    with open(path, encoding="utf-8") as handle:
        doc = json.load(handle)
    chosen = adapter or detect(doc)
    spans, claims, constraints = parse_otlp(doc) if chosen == "native" else adapt(doc, adapter=chosen)
    run_ids = list(OrderedDict((row["run_id"], None) for row in spans))
    existing = existing_run_ids(bolt_driver, run_ids)
    if existing:
        raise RunExistsError(existing)

    init_schema(bolt_driver)
    grouped = OrderedDict((run_id, []) for run_id in run_ids)
    for row in spans:
        grouped[row["run_id"]].append(_properties(row))
    claims_by_run = {run_id: [] for run_id in run_ids}
    for claim in claims:
        row = dict(claim)
        row["verified"] = row["verified"] == "true"
        claims_by_run[row["run_id"]].append(row)
    constraints_by_run = {run_id: [] for run_id in run_ids}
    for constraint in constraints:
        constraints_by_run[constraint["run_id"]].append(constraint)

    stats = {
        "runs": 0,
        "spans": 0,
        "claims": len(claims),
        "constraints": len(constraints),
        "payloads": 0,
        "raw_bytes": 0,
    }
    blob_bytes = {}
    stats["exhausted"] = 0
    with bolt_driver.session() as session:
        for run_id, rows in grouped.items():
            payload_rows = []
            run_payloads = 0
            run_raw = 0
            run_blob_bytes = {}
            for row in rows:
                for field, edge in (("args", "READ_BLOB"), ("result", "WROTE_BLOB")):
                    text = row.get(field)
                    if text is None:
                        continue
                    blob_hash = validate_blob_hash(
                        hashlib.sha256(text.encode()).hexdigest()
                    )
                    size = len(text.encode())
                    run_payloads += 1
                    run_raw += size
                    run_blob_bytes.setdefault(blob_hash, size)
                    payload_rows.append(
                        {
                            "span_id": row["span_id"],
                            "hash": blob_hash,
                            "text": text,
                            "bytes": size,
                            "edge": edge,
                        }
                    )

            def work(run_id=run_id, rows=rows, payload_rows=payload_rows):
                tx = session.begin_transaction()
                try:
                    tx.run("CREATE (:Run {run_id: $run_id})", run_id=run_id).consume()
                    tx.run(
                        "UNWIND $rows AS props CREATE (s:Span) SET s += props",
                        rows=rows,
                    ).consume()
                    child_pairs = [
                        (row["span_id"], row["parent"]) for row in rows if row.get("parent")
                    ]
                    tx.run(
                        "UNWIND $pairs AS pair "
                        "MATCH (child:Span {run_id: $run_id, span_id: pair[0]}) "
                        "MATCH (parent:Span {run_id: $run_id, span_id: pair[1]}) "
                        "CREATE (child)-[:CHILD_OF]->(parent)",
                        pairs=child_pairs,
                        run_id=run_id,
                    ).consume()
                    followed_pairs = [
                        (left["span_id"], right["span_id"])
                        for left, right in pairwise(rows)
                    ]
                    tx.run(
                        "UNWIND $pairs AS pair "
                        "MATCH (left:Span {run_id: $run_id, span_id: pair[0]}) "
                        "MATCH (right:Span {run_id: $run_id, span_id: pair[1]}) "
                        "CREATE (left)-[:FOLLOWED_BY]->(right)",
                        pairs=followed_pairs,
                        run_id=run_id,
                    ).consume()
                    claim_rows = claims_by_run[run_id]
                    tx.run(
                        "UNWIND $rows AS row CREATE (c:Claim) "
                        "SET c += {run_id: row.run_id, claim_id: row.claim_id, "
                        "text: row.text, verified: row.verified}",
                        rows=claim_rows,
                    ).consume()
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (c:Claim {run_id: $run_id, claim_id: row.claim_id}) "
                        "MATCH (s:Span {run_id: $run_id, span_id: row.span_id}) "
                        "CREATE (c)-[:EMITTED_BY]->(s)",
                        rows=claim_rows,
                        run_id=run_id,
                    ).consume()
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (c:Claim {run_id: $run_id, claim_id: row.claim_id}) "
                        "MATCH (s:Span {run_id: $run_id, span_id: row.derived_from_span_id}) "
                        "CREATE (c)-[:DERIVED_FROM]->(s)",
                        rows=[row for row in claim_rows if row.get("derived_from_span_id")],
                        run_id=run_id,
                    ).consume()
                    constraint_rows = constraints_by_run[run_id]
                    tx.run(
                        "UNWIND $rows AS row CREATE (k:Constraint) "
                        "SET k += {run_id: row.run_id, id: row.constraint_id, text: row.text}",
                        rows=constraint_rows,
                    ).consume()
                    carry_rows = [
                        {"span_id": span_id, "constraint_id": row["constraint_id"]}
                        for row in constraint_rows
                        for span_id in row["carrier_span_ids"]
                    ]
                    tx.run(
                        "UNWIND $rows AS row "
                        "MATCH (s:Span {run_id: $run_id, span_id: row.span_id}) "
                        "MATCH (k:Constraint {run_id: $run_id, id: row.constraint_id}) "
                        "CREATE (s)-[:CARRIES_CONSTRAINT]->(k)",
                        rows=carry_rows,
                        run_id=run_id,
                    ).consume()
                    blob_edge_statements = {
                        "READ_BLOB": (
                            "UNWIND $rows AS row "
                            "MERGE (b:ContentBlob {hash: row.hash}) "
                            "ON CREATE SET b.text = row.text, b.bytes = row.bytes "
                            "WITH row, b "
                            "MATCH (s:Span {run_id: $run_id, span_id: row.span_id}) "
                            "CREATE (s)-[:READ_BLOB]->(b)"
                        ),
                        "WROTE_BLOB": (
                            "UNWIND $rows AS row "
                            "MERGE (b:ContentBlob {hash: row.hash}) "
                            "ON CREATE SET b.text = row.text, b.bytes = row.bytes "
                            "WITH row, b "
                            "MATCH (s:Span {run_id: $run_id, span_id: row.span_id}) "
                            "CREATE (s)-[:WROTE_BLOB]->(b)"
                        ),
                    }
                    for edge_type, statement in blob_edge_statements.items():
                        edge_rows = [r for r in payload_rows if r["edge"] == edge_type]
                        tx.run(
                            statement,
                            rows=edge_rows,
                            run_id=run_id,
                        ).consume()
                    tx.commit()
                except Exception:
                    tx.close()
                    raise

            outcome = write_transaction_with_retry(work, INGEST_RETRY_BUDGET)
            if not outcome["acknowledged"]:
                stats["exhausted"] += 1
                raise IngestExhaustedError(run_id, outcome["attempts"])
            stats["runs"] += 1
            stats["spans"] += len(rows)
            stats["payloads"] += run_payloads
            stats["raw_bytes"] += run_raw
            for blob_hash, size in run_blob_bytes.items():
                blob_bytes.setdefault(blob_hash, size)
    stats["unique_blobs"] = len(blob_bytes)
    stats["unique_bytes"] = sum(blob_bytes.values())
    return stats
