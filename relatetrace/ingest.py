"""OTLP file ingest through one Relate serve writer."""
from __future__ import annotations

import json
from collections import OrderedDict

from .otlp import parse_otlp
from .store import existing_run_ids, init_schema


def _properties(row):
    return {key: value for key, value in row.items() if value is not None}


def ingest_file(path, bolt_driver):
    with open(path, encoding="utf-8") as handle:
        doc = json.load(handle)
    spans, _claims, _constraints = parse_otlp(doc)
    run_ids = list(OrderedDict((row["run_id"], None) for row in spans))
    existing = existing_run_ids(bolt_driver, run_ids)
    if existing:
        names = ", ".join(sorted(existing))
        raise ValueError(f"run already exists, refusing whole file: {names}")

    init_schema(bolt_driver)
    grouped = OrderedDict((run_id, []) for run_id in run_ids)
    for row in spans:
        grouped[row["run_id"]].append(_properties(row))

    written = {"runs": 0, "spans": 0}
    with bolt_driver.session() as session:
        for run_id, rows in grouped.items():
            tx = session.begin_transaction()
            try:
                tx.run("CREATE (:Run {run_id: $run_id})", run_id=run_id).consume()
                tx.run(
                    "UNWIND $rows AS props CREATE (s:Span) SET s += props",
                    rows=rows,
                ).consume()
                tx.commit()
            except Exception:
                tx.close()
                raise
            written["runs"] += 1
            written["spans"] += len(rows)
    return written
