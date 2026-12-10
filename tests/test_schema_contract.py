"""Reference-schema contract check: docs/schema.sql loaded into SQLite."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from itertools import pairwise
from pathlib import Path

import pytest

from relatetrace.otlp import parse_otlp

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "docs" / "schema.sql"
FIXTURE = ROOT / "fixtures" / "synthetic_runs.otlp.json"

NEGATIVE_CASES = {
    "blob hash same length, non-hex": (
        "INSERT INTO content_blob(hash, text, bytes) VALUES ('" + "g" * 64 + "', 'x', 1)"),
    "blob hash same length, uppercase hex": (
        "INSERT INTO content_blob(hash, text, bytes) VALUES ('" + "ABCDEF0123456789" * 4 + "', 'x', 1)"),
    "blob hash NULL": (
        "INSERT INTO content_blob(hash, text, bytes) VALUES (NULL, 'x', 1)"),
    "args_hash same length, non-hex": (
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq, args_hash)"
        " SELECT run_id, 'x-hex-neg', 'OK', 0, 0, 996, 'gggggggggggggggg' FROM run LIMIT 1"),
    "args_hash same length, uppercase hex": (
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq, args_hash)"
        " SELECT run_id, 'x-hex-up', 'OK', 0, 0, 996, 'ABCDEF0123456789' FROM run LIMIT 1"),
    "duplicate span key in run": (
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq)"
        " SELECT run_id, span_id, 'OK', 0, 0, 999 FROM span LIMIT 1"),
    "duplicate seq in run": (
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq)"
        " SELECT run_id, 'x-dup-seq', 'OK', 0, 0, seq FROM span WHERE seq = 0 LIMIT 1"),
    "unknown status value": (
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq)"
        " SELECT run_id, 'x-bad-status', 'UNSET', 0, 0, 1000 FROM run LIMIT 1"),
    "dangling CHILD_OF endpoint": (
        "INSERT INTO child_of(run_id, child_span_id, parent_span_id)"
        " SELECT run_id, 'missing-child', 'missing-parent' FROM run LIMIT 1"),
    "claim without verified flag": (
        "INSERT INTO claim(run_id, claim_id, text, verified, emitted_span_id)"
        " SELECT run_id, 'x-claim', 't', NULL, span_id FROM span LIMIT 1"),
    "blob hash not 64 characters": (
        "INSERT INTO content_blob(hash, text, bytes) VALUES ('abc', 'x', 1)"),
}

POSITIVE_CASES = {
    "lowercase 64-hex blob hash accepted": (
        "INSERT INTO content_blob(hash, text, bytes) VALUES ('" + "0123456789abcdef" * 4 + "', 'x', 1)"),
    "lowercase 16-hex args_hash accepted": (
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq, args_hash)"
        " SELECT run_id, 'x-hex-ok', 'OK', 0, 0, 995, '0123456789abcdef' FROM run LIMIT 1"),
}


@pytest.fixture(scope="module")
def conn():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))

    with open(FIXTURE, encoding="utf-8") as handle:
        doc = json.load(handle)
    spans, claims, constraints = parse_otlp(doc)

    runs = sorted({row["run_id"] for row in spans})
    connection.executemany("INSERT INTO run(run_id) VALUES (?)", [(r,) for r in runs])

    blobs = {}
    for row in spans:
        for field, key in (("args", "args_blob"), ("result", "result_blob")):
            text = row.get(field)
            if text is None:
                row[key] = None
                continue
            data = text.encode()
            blob_hash = hashlib.sha256(data).hexdigest()
            blobs.setdefault(blob_hash, {"text": text, "bytes": len(data)})
            row[key] = blob_hash
    connection.executemany(
        "INSERT INTO content_blob(hash, text, bytes) VALUES (?, ?, ?)",
        [(h, b["text"], b["bytes"]) for h, b in blobs.items()],
    )
    connection.executemany(
        "INSERT INTO span(run_id, span_id, agent, kind, op, tool_name, call_id, status, error_type,"
        " started_ms, ended_ms, outcome, args_hash, seq, target_agent)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                r["run_id"], r["span_id"], r["agent"], r["kind"], r["op"], r["tool_name"],
                r["call_id"], r["status"], r["error_type"], r["started_ms"], r["ended_ms"],
                r["outcome"], r["args_hash"], r["seq"], r["target_agent"],
            )
            for r in spans
        ],
    )
    connection.executemany(
        "INSERT INTO read_blob(run_id, span_id, blob_hash) VALUES (?, ?, ?)",
        [(r["run_id"], r["span_id"], r["args_blob"]) for r in spans if r["args_blob"]],
    )
    connection.executemany(
        "INSERT INTO wrote_blob(run_id, span_id, blob_hash) VALUES (?, ?, ?)",
        [(r["run_id"], r["span_id"], r["result_blob"]) for r in spans if r["result_blob"]],
    )
    connection.executemany(
        "INSERT INTO child_of(run_id, child_span_id, parent_span_id) VALUES (?, ?, ?)",
        [(r["run_id"], r["span_id"], r["parent"]) for r in spans if r["parent"]],
    )
    by_run = {}
    for row in spans:
        by_run.setdefault(row["run_id"], []).append(row)
    follows = []
    for group in by_run.values():
        ordered = sorted(group, key=lambda r: r["seq"])
        follows.extend(
            (group[0]["run_id"], left["span_id"], right["span_id"])
            for left, right in pairwise(ordered)
        )
    connection.executemany(
        "INSERT INTO followed_by(run_id, from_span_id, to_span_id) VALUES (?, ?, ?)", follows
    )
    connection.executemany(
        "INSERT INTO claim(run_id, claim_id, text, verified, emitted_span_id, derived_from_span_id)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [
            (
                c["run_id"], c["claim_id"], c["text"], int(c["verified"] == "true"),
                c["span_id"], c["derived_from_span_id"],
            )
            for c in claims
        ],
    )
    connection.executemany(
        "INSERT INTO constraint_node(run_id, id, text) VALUES (?, ?, ?)",
        sorted({(c["run_id"], c["constraint_id"], c["text"]) for c in constraints}),
    )
    connection.executemany(
        "INSERT INTO carries_constraint(run_id, span_id, constraint_id) VALUES (?, ?, ?)",
        [
            (c["run_id"], span_id, c["constraint_id"])
            for c in constraints
            for span_id in c["carrier_span_ids"]
        ],
    )
    connection.commit()
    yield connection
    connection.close()


def test_eleven_negative_rows_rejected(conn):
    results = {}
    for name, sql in NEGATIVE_CASES.items():
        try:
            conn.execute(sql)
            results[name] = False
        except sqlite3.IntegrityError:
            results[name] = True
        finally:
            conn.rollback()
    assert len(results) == 11
    assert all(results.values()), [k for k, v in results.items() if not v]


def test_two_positive_controls_accepted(conn):
    for name, sql in POSITIVE_CASES.items():
        conn.execute(sql)
        conn.rollback()


def test_cross_run_payload_one_blob_row_two_run_scoped_rows(conn):
    run_id, span_id, blob = conn.execute(
        "SELECT run_id, span_id, blob_hash FROM read_blob ORDER BY run_id, span_id LIMIT 1"
    ).fetchone()
    before = conn.execute("SELECT count(*) FROM content_blob").fetchone()[0]
    conn.execute("INSERT INTO run(run_id) VALUES ('x-cross-run')")
    conn.execute(
        "INSERT INTO span(run_id, span_id, status, started_ms, ended_ms, seq)"
        " VALUES ('x-cross-run', 'x-cross-span', 'OK', 0, 0, 0)"
    )
    conn.execute(
        "INSERT INTO read_blob(run_id, span_id, blob_hash) VALUES ('x-cross-run', 'x-cross-span', ?)",
        (blob,),
    )
    after = conn.execute("SELECT count(*) FROM content_blob").fetchone()[0]
    readers = conn.execute(
        "SELECT count(*) FROM read_blob WHERE blob_hash = ?", (blob,)
    ).fetchone()[0]
    conn.rollback()
    assert before == after == 12
    assert readers >= 2


def test_reference_indexes_exist(conn):
    names = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'span_%'"
        )
    }
    assert "span_guardrail" in names
    assert "span_m2" in names
    assert sqlite3.sqlite_version_info >= (3, 40)
