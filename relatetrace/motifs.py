"""Deterministic failure-motif queries, run-bound per D-020."""
from __future__ import annotations

from .queries import WINDOW_QUERY

MOTIF_WINDOW_SPANS = 5
THRASH_WINDOW_MS = 60000
THRASH_REPEATS = 3

M1_SYCOPHANTIC_CONSENSUS = """
MATCH (f:Span {run_id: $run}) WHERE f.status = 'ERROR'
MATCH (r:Span {run_id: $run, kind: 'review', outcome: 'approve'})
WHERE r.seq > f.seq AND r.seq - f.seq <= $window
  AND NOT EXISTS {
    MATCH (v:Span {run_id: $run, kind: 'verify', status: 'OK'})
    WHERE v.seq > f.seq AND v.seq < r.seq
  }
RETURN count(*) AS hits"""

M3_UNSUPPORTED_CLAIM = """
MATCH (c:Claim {run_id: $run, verified: false})
RETURN count(c) AS hits"""

M3_DERIVATIONS = """
MATCH (c:Claim {run_id: $run, verified: false})-[:DERIVED_FROM]->(s:Span {run_id: $run})
RETURN s.span_id AS span_id"""

M4_DROPPED_CONSTRAINT = """
MATCH (h:Span {run_id: $run, kind: 'handoff'})-[:CARRIES_CONSTRAINT]->(k:Constraint)
WHERE NOT EXISTS {
  MATCH (later:Span {run_id: $run, agent: h.target_agent})-[:CARRIES_CONSTRAINT]->(k)
  WHERE later.seq > h.seq
}
RETURN count(*) AS hits"""


def _hits(result):
    return int(result.single()["hits"]) > 0


def run_m1_m3_m4(bolt_driver, run_id, window=MOTIF_WINDOW_SPANS):
    with bolt_driver.session() as session:
        m1 = _hits(session.run(M1_SYCOPHANTIC_CONSENSUS, run=run_id, window=window))
        m3_rows = list(session.run(M3_UNSUPPORTED_CLAIM, run=run_id))
        m3 = int(m3_rows[0]["hits"]) > 0
        derivations = sorted(
            row["span_id"] for row in session.run(M3_DERIVATIONS, run=run_id)
        )
        m4 = _hits(session.run(M4_DROPPED_CONSTRAINT, run=run_id))
    return {"M1": m1, "M3": m3, "M4": m4, "M3_derivations": derivations}


def m2_windows(bolt_driver, run_id, window_ms=THRASH_WINDOW_MS, min_calls=THRASH_REPEATS):
    """Distinct same-key tool-span windows within window_ms, sorted members."""
    with bolt_driver.session() as session:
        rows = list(
            session.run(
                WINDOW_QUERY,
                run=run_id,
                window_ms=window_ms,
                repeats=min_calls,
            )
        )
        seqs = {
            row["span_id"]: row["seq"]
            for row in session.run(
                "MATCH (s:Span {run_id: $run}) RETURN s.span_id AS span_id, s.seq AS seq",
                run=run_id,
            )
        }
    seen = set()
    windows = []
    for row in rows:
        members = sorted(row["window"], key=lambda span_id: (seqs[span_id], span_id))
        key = tuple(members)
        if len(members) >= min_calls and key not in seen:
            seen.add(key)
            windows.append(members)
    return sorted(windows)
