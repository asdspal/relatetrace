#!/usr/bin/env python3
"""Generate OTLP JSON runs in the fixture shape at a chosen span count.

Full runs carry 22 spans. The final run carries N mod 22 spans, taken as the
first k spans of the 22-span run shape. Run IDs are fresh per --run-prefix and
never start with `wr-`.
"""
from __future__ import annotations

import argparse
import json
import sys

SPANS_PER_RUN = 22
BASE_NS = 1_000_000_000_000
TOOLS = ["run_tests", "read_file", "write_file", "search"]


def kv(key, value):
    return {"key": key, "value": {"stringValue": value}}


def span(run, index):
    tool = TOOLS[index % len(TOOLS)]
    error = index % 5 == 0
    start = BASE_NS + index * 1_000_000_000
    attributes = [
        kv("gen_ai.operation.name", "execute_tool"),
        kv("gen_ai.agent.name", "coder"),
        kv("relate.span.kind", "tool"),
        kv("relate.run.id", run),
        kv("gen_ai.tool.name", tool),
        kv("gen_ai.tool.call.id", f"c{index}"),
        kv("gen_ai.tool.call.arguments", json.dumps({"i": index % 4}, sort_keys=True)),
        kv("gen_ai.tool.call.result", "FAILED 1" if error else "ok"),
    ]
    if error:
        attributes.append(kv("error.type", "_OTHER"))
    return {
        "traceId": run,
        "spanId": f"{run}-s{index:02d}",
        "parentSpanId": "",
        "name": f"execute_tool {tool}",
        "kind": 1,
        "startTimeUnixNano": str(start),
        "endTimeUnixNano": str(start + 500_000_000),
        "attributes": attributes,
        "status": {"code": 2 if error else 1},
        "events": [],
    }


def generate(total_spans, run_prefix="scale"):
    if run_prefix.startswith("wr-"):
        raise ValueError("run prefix must not start with wr-")
    spans = []
    full, remainder = divmod(total_spans, SPANS_PER_RUN)
    run_count = full + (1 if remainder else 0)
    for run_index in range(run_count):
        run = f"{run_prefix}-r{run_index:04d}"
        count = SPANS_PER_RUN if run_index < full else remainder
        for index in range(count):
            spans.append(span(run, index))
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [kv("service.name", "relatetrace-scale")]},
                "scopeSpans": [{"scope": {"name": "synthetic"}, "spans": spans}],
            }
        ]
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--spans", type=int, required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--run-prefix", default="scale")
    args = parser.parse_args(argv)
    doc = generate(args.spans, args.run_prefix)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(doc, handle)
    count = sum(
        len(scope["spans"])
        for resource in doc["resourceSpans"]
        for scope in resource["scopeSpans"]
    )
    print(json.dumps({"spans": count, "out": args.out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
