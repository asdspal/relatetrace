"""Bulk ingest path (R-103, specs.md S3): canonical trace -> CSV -> relate import.

Shape honesty contract: bulk stores are analytically equivalent to streaming
ones - same runs/spans/claims/constraints and the same structural edge types -
with ONE documented difference: args/result text is stored inline on the span
rather than externalized into ContentBlob nodes. The differential test
compares counts and property values, never blob internals.
"""
from __future__ import annotations

import csv
import json
import subprocess
from collections import OrderedDict
from itertools import pairwise
from pathlib import Path

from .adapters import adapt, detect
from .otlp import parse_otlp

SPAN_TYPES = {
    "run_id": "string", "span_id": "string", "parent": "string", "agent": "string",
    "kind": "string", "op": "string", "tool_name": "string", "call_id": "string",
    "status": "string", "error_type": "string", "started_ms": "int", "ended_ms": "int",
    "outcome": "string", "target_agent": "string", "args_hash": "string",
    "attrs": "string", "name": "string", "seq": "int", "args": "string", "result": "string",
}


class BulkImportError(RuntimeError):
    pass


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _props(row, columns):
    return ["" if row.get(col) is None else str(row[col]) for col in columns]


def write_csvs(directory, spans, claims, constraints):
    """Emit neo4j-admin-compatible CSVs. Returns {label_or_type: path}."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    out = {}

    run_ids = list(OrderedDict((row["run_id"], None) for row in spans))

    runs_path = directory / "runs.csv"
    _write_csv(runs_path, ["id:ID", "run_id:string"], [[rid, rid] for rid in run_ids])
    out["Run"] = runs_path

    span_cols = sorted(SPAN_TYPES)
    header = ["id:ID"] + [f"{col}:{SPAN_TYPES[col]}" for col in span_cols]
    rows = [
        [f"{row['run_id']}/{row['span_id']}"] + _props(row, span_cols)
        for row in spans
    ]
    spans_path = directory / "spans.csv"
    _write_csv(spans_path, header, rows)
    out["Span"] = spans_path

    rels = {etype: [] for etype in
            ("CHILD_OF", "FOLLOWED_BY", "EMITTED_BY", "DERIVED_FROM", "CARRIES_CONSTRAINT")}

    by_run = OrderedDict((rid, []) for rid in run_ids)
    for row in spans:
        by_run[row["run_id"]].append(row)
    for run_id, members in by_run.items():
        for row in members:
            if row.get("parent"):
                rels["CHILD_OF"].append(
                    [f"{run_id}/{row['span_id']}", f"{run_id}/{row['parent']}"]
                )
        for left, right in pairwise(members):
            rels["FOLLOWED_BY"].append(
                [f"{run_id}/{left['span_id']}", f"{run_id}/{right['span_id']}"]
            )

    claim_list = list(claims or [])
    constraint_list = list(constraints or [])

    if claim_list:
        path = directory / "claims.csv"
        _write_csv(
            path,
            ["id:ID", "run_id:string", "claim_id:string", "text:string", "verified:boolean"],
            [
                [f"{c['run_id']}/{c['claim_id']}", c["run_id"], c["claim_id"],
                 c.get("text", ""), str(c.get("verified")).lower()]
                for c in claim_list
            ],
        )
        out["Claim"] = path
        for c in claim_list:
            if c.get("span_id"):
                rels["EMITTED_BY"].append(
                    [f"{c['run_id']}/{c['claim_id']}", f"{c['run_id']}/{c['span_id']}"]
                )
            if c.get("derived_from_span_id"):
                rels["DERIVED_FROM"].append(
                    [f"{c['run_id']}/{c['claim_id']}", f"{c['run_id']}/{c['derived_from_span_id']}"]
                )

    if constraint_list:
        path = directory / "constraints.csv"
        _write_csv(
            path,
            ["id:ID", "run_id:string", "constraint_id:string", "text:string"],
            [
                [f"{c['run_id']}/{c['constraint_id']}", c["run_id"], c["constraint_id"],
                 c.get("text", "")]
                for c in constraint_list
            ],
        )
        out["Constraint"] = path
        for c in constraint_list:
            for span_id in c.get("carrier_span_ids", []):
                rels["CARRIES_CONSTRAINT"].append(
                    [f"{c['run_id']}/{span_id}", f"{c['run_id']}/{c['constraint_id']}"]
                )

    rel_paths = {}
    for etype, pairs in rels.items():
        if not pairs:
            continue
        path = directory / f"rel_{etype.lower()}.csv"
        _write_csv(path, [":START_ID", ":END_ID"], pairs)
        rel_paths[etype] = path
    return out, rel_paths


def bulk_ingest(input_path, database, adapter=None, relate_bin="relate", scratch=None):
    """Parse input, emit CSVs, run relate import into a NEW store.
    Refuses an existing database path outright (specs S3)."""
    database = Path(database)
    if database.exists():
        raise BulkImportError(
            f"bulk import builds new stores only; path exists: {database}"
        )
    with open(input_path, encoding="utf-8") as handle:
        doc = json.load(handle)
    chosen = adapter or detect(doc)
    spans, claims, constraints = (
        parse_otlp(doc) if chosen == "native" else adapt(doc, adapter=chosen)
    )

    scratch_dir = Path(scratch) if scratch else database.parent / (database.name + ".bulkcsv")
    node_files, rel_files = write_csvs(scratch_dir, spans, claims, constraints)

    command = [relate_bin, "import", "--database", str(database)]
    for label, path in node_files.items():
        command += ["--nodes", f"{label}={path}"]
    for etype, path in rel_files.items():
        command += ["--relationships", f"{etype}={path}"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise BulkImportError(
            f"relate import failed ({result.returncode}): {result.stderr[-400:]}"
        )
    summary = json.loads(result.stdout.strip().splitlines()[-1]) if result.stdout.strip() else {}
    return {
        "adapter": chosen,
        "spans": len(spans),
        "runs": len({row["run_id"] for row in spans}),
        "claims": len(claims or []),
        "constraints": len(constraints or []),
        "csv_dir": str(scratch_dir),
        "import_summary": summary,
    }
