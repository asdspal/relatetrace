"""Deterministic failure-motif queries, run-bound per D-020."""
from __future__ import annotations

from .backends import as_runner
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


def run_m1_m3_m4(backend, run_id, window=MOTIF_WINDOW_SPANS):
    runner = as_runner(backend)
    m1 = int(runner(M1_SYCOPHANTIC_CONSENSUS, {"run": run_id, "window": window})[0]["hits"]) > 0
    m3 = int(runner(M3_UNSUPPORTED_CLAIM, {"run": run_id})[0]["hits"]) > 0
    derivations = sorted(
        row["span_id"] for row in runner(M3_DERIVATIONS, {"run": run_id})
    )
    m4 = int(runner(M4_DROPPED_CONSTRAINT, {"run": run_id})[0]["hits"]) > 0
    return {"M1": m1, "M3": m3, "M4": m4, "M3_derivations": derivations}

def m2_windows(backend, run_id, window_ms=THRASH_WINDOW_MS, min_calls=THRASH_REPEATS):
    """Distinct same-key tool-span windows within window_ms, sorted members."""
    runner = as_runner(backend)
    rows = runner(
        WINDOW_QUERY,
        {"run": run_id, "window_ms": window_ms, "repeats": min_calls},
    )
    seqs = {
        row["span_id"]: row["seq"]
        for row in runner(
            "MATCH (s:Span {run_id: $run}) RETURN s.span_id AS span_id, s.seq AS seq",
            {"run": run_id},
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


M1_DETAIL = """
MATCH (f:Span {run_id: $run}) WHERE f.status = 'ERROR'
MATCH (r:Span {run_id: $run, kind: 'review', outcome: 'approve'})
WHERE r.seq > f.seq AND r.seq - f.seq <= $window
  AND NOT EXISTS {
    MATCH (v:Span {run_id: $run, kind: 'verify', status: 'OK'})
    WHERE v.seq > f.seq AND v.seq < r.seq
  }
RETURN f.span_id AS failed, r.span_id AS review
ORDER BY failed, review"""

M4_DETAIL = """
MATCH (h:Span {run_id: $run, kind: 'handoff'})-[:CARRIES_CONSTRAINT]->(k:Constraint)
WHERE NOT EXISTS {
  MATCH (later:Span {run_id: $run, agent: h.target_agent})-[:CARRIES_CONSTRAINT]->(k)
  WHERE later.seq > h.seq
}
RETURN h.span_id AS handoff, k.id AS constraint_id
ORDER BY handoff"""

RUN_LIST = "MATCH (r:Run) RETURN r.run_id AS run_id ORDER BY run_id"


def scan_findings(backend, run_id, window=MOTIF_WINDOW_SPANS):
    """All motif findings for one run, as a deterministically sorted list."""
    runner = as_runner(backend)
    findings = []
    for row in runner(M1_DETAIL, {"run": run_id, "window": window}):
        findings.append({
            "motif": "M1",
            "run": run_id,
            "spans": sorted([row["failed"], row["review"]]),
            "window": None,
        })
    for members in m2_windows(backend, run_id):
        findings.append({
            "motif": "M2",
            "run": run_id,
            "spans": list(members),
            "window": list(members),
        })
    derivations = sorted(
        row["span_id"] for row in runner(M3_DERIVATIONS, {"run": run_id})
    )
    if derivations:
        findings.append({
            "motif": "M3",
            "run": run_id,
            "spans": derivations,
            "window": None,
        })
    for row in runner(M4_DETAIL, {"run": run_id}):
        findings.append({
            "motif": "M4",
            "run": run_id,
            "spans": [row["handoff"]],
            "constraint": row["constraint_id"],
            "window": None,
        })
    return sorted(findings, key=lambda f: (f["run"], f["motif"], f["spans"]))
