#!/usr/bin/env python3
"""Independent oracle for span ordering and relationship endpoint pairs."""
from __future__ import annotations

import json
import sys
from itertools import pairwise


def attributes(span):
    return {kv["key"]: kv["value"].get("stringValue") for kv in span.get("attributes", [])}


def spans_from(path):
    with open(path, encoding="utf-8") as handle:
        doc = json.load(handle)
    spans = []
    for resource in doc["resourceSpans"]:
        for scope in resource["scopeSpans"]:
            spans.extend(scope["spans"])
    return spans


def expected_pairs(path):
    spans = spans_from(path)
    child_of = []
    followed_by = []
    properties = {}
    grouped = {}
    for span in spans:
        attrs = attributes(span)
        run = attrs["relate.run.id"]
        started_ms = int(span["startTimeUnixNano"]) // 1_000_000
        row = {
            "span_id": span["spanId"],
            "run_id": run,
            "parent": span.get("parentSpanId", ""),
            "started_ms": started_ms,
            "agent": attrs.get("gen_ai.agent.name", ""),
            "kind": attrs.get("relate.span.kind", ""),
            "op": attrs.get("gen_ai.operation.name", ""),
            "tool_name": attrs.get("gen_ai.tool.name"),
            "seq": None,
        }
        properties[span["spanId"]] = row
        grouped.setdefault(run, []).append(row)
        if row["parent"]:
            child_of.append((row["span_id"], row["parent"]))
    for group in grouped.values():
        ordered = sorted(group, key=lambda row: (row["started_ms"], row["span_id"]))
        for seq, row in enumerate(ordered):
            row["seq"] = seq
        for left, right in pairwise(ordered):
            followed_by.append((left["span_id"], right["span_id"]))
    return child_of, followed_by, properties


def main():
    child_of, followed_by, _ = expected_pairs(sys.argv[1] if len(sys.argv) > 1 else "fixtures/synthetic_runs.otlp.json")
    print(f"CHILD_OF={len(child_of)} FOLLOWED_BY={len(followed_by)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
