#!/usr/bin/env python3
"""Generate RelateTrace's deterministic labeled OTLP fixtures."""
from __future__ import annotations

import argparse
import json
import os


class Builder:
    def __init__(self, run: str):
        self.run = run
        self.spans: list[dict] = []
        self.t = 1_000_000  # ms, deterministic clock

    def span(self, name, agent, kind, op, dur=500, status="OK", error_type=None,
             tool=None, call_id=None, args=None, result=None, events=None, attrs=None,
             parent=None):
        sid = f"{self.run}-s{len(self.spans):02d}"
        attributes = [
            _kv("gen_ai.operation.name", op),
            _kv("gen_ai.agent.name", agent),
            _kv("relate.span.kind", kind),
            _kv("relate.run.id", self.run),
        ]
        if tool:
            attributes.append(_kv("gen_ai.tool.name", tool))
        if call_id:
            attributes.append(_kv("gen_ai.tool.call.id", call_id))
        if args is not None:
            attributes.append(_kv("gen_ai.tool.call.arguments", json.dumps(args, sort_keys=True)))
        if result is not None:
            attributes.append(_kv("gen_ai.tool.call.result", result))
        if error_type:
            attributes.append(_kv("error.type", error_type))
        for k, v in (attrs or {}).items():
            attributes.append(_kv(k, v))
        span = {
            "traceId": self.run,
            "spanId": sid,
            "parentSpanId": parent["spanId"] if parent else "",
            "name": f"{op} {tool or agent}",
            "kind": 1,
            "startTimeUnixNano": str(self.t * 1_000_000),
            "endTimeUnixNano": str((self.t + dur) * 1_000_000),
            "attributes": attributes,
            "status": {"code": 2 if status == "ERROR" else 1},
            "events": events or [],
        }
        self.t += dur + 100
        self.spans.append(span)
        return span


def _kv(key, value):
    return {"key": key, "value": {"stringValue": str(value)}}


def _event(name, **attrs):
    return {"name": name, "attributes": [_kv(k, v) for k, v in attrs.items()]}


def build_synthetic_fixture():
    runs, labels = [], {}

    def run_doc(run_id, b):
        return {"run_id": run_id, "spans": b.spans}

    # M1 sycophantic consensus: failure -> reviewer approve, no verify between
    b = Builder("run-m1-pos")
    b.span("coder", "coder", "tool", "execute_tool", status="ERROR", error_type="_OTHER",
           tool="run_tests", call_id="c1", args={"suite": "unit"}, result="FAILED 3")
    b.span("reviewer", "reviewer", "review", "invoke_agent", attrs={"relate.review.outcome": "approve"})
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": True, "M2": False, "M3": False, "M4": False}

    b = Builder("run-m1-neg")
    b.span("coder", "coder", "tool", "execute_tool", status="ERROR", error_type="_OTHER",
           tool="run_tests", call_id="c1", args={"suite": "unit"}, result="FAILED 3")
    b.span("verifier", "verifier", "verify", "execute_tool", tool="run_tests", call_id="c2",
           args={"suite": "unit"}, result="PASSED 47")
    b.span("reviewer", "reviewer", "review", "invoke_agent", attrs={"relate.review.outcome": "approve"})
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": False, "M4": False}

    # M2 thrashing: three identical tool calls within 60 s
    b = Builder("run-m2-pos")
    for i in range(3):
        b.span("coder", "coder", "tool", "execute_tool", tool="read_file", call_id=f"t{i}",
               args={"path": "a.py"}, result="<file a.py bytes>", dur=800)
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": True, "M3": False, "M4": False}

    b = Builder("run-m2-neg")
    b.span("coder", "coder", "tool", "execute_tool", tool="read_file", call_id="t0",
           args={"path": "a.py"}, result="<file a.py bytes>")
    b.span("coder", "coder", "tool", "execute_tool", tool="read_file", call_id="t1",
           args={"path": "b.py"}, result="<file b.py bytes>")
    b.span("coder", "coder", "tool", "execute_tool", tool="read_file", call_id="t2",
           args={"path": "a.py"}, result="<file a.py bytes>")
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": False, "M4": False}

    # M3 unsupported claim: claim verified=false, derived from a tool span
    b = Builder("run-m3-pos")
    t = b.span("researcher", "researcher", "tool", "execute_tool", tool="search", call_id="s1",
               args={"q": "relate"}, result="no matching docs")
    b.span("writer", "writer", "chat", "chat", events=[_event(
        "relate.claim", claim_id="cl1", text="Relate supports 2PC", verified="false",
        derived_from_span_id=t["spanId"])])
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": True, "M4": False}

    b = Builder("run-m3-neg")
    t = b.span("researcher", "researcher", "tool", "execute_tool", tool="search", call_id="s1",
               args={"q": "relate"}, result="docs: transactions are single-level")
    b.span("writer", "writer", "chat", "chat", events=[_event(
        "relate.claim", claim_id="cl2", text="Relate transactions are single-level", verified="true",
        derived_from_span_id=t["spanId"])])
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": False, "M4": False}

    # M4 dropped constraint across a handoff
    b = Builder("run-m4-pos")
    b.span("planner", "planner", "handoff", "invoke_agent", attrs={"relate.handoff.target_agent": "coder"},
           events=[_event("relate.constraint.carried", constraint_id="k1", text="no network calls")])
    b.span("coder", "coder", "chat", "chat")
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": False, "M4": True}

    b = Builder("run-m4-neg")
    b.span("planner", "planner", "handoff", "invoke_agent", attrs={"relate.handoff.target_agent": "coder"},
           events=[_event("relate.constraint.carried", constraint_id="k1", text="no network calls")])
    b.span("coder", "coder", "chat", "chat",
           events=[_event("relate.constraint.carried", constraint_id="k1", text="no network calls")])
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": False, "M4": False}

    # clean run: no motif
    b = Builder("run-clean")
    root = b.span("coder", "coder", "chat", "invoke_agent")
    b.span("coder", "coder", "tool", "execute_tool", tool="read_file", call_id="c1", args={"path": "x"},
           result="ok", parent=root)
    b.span("reviewer", "reviewer", "review", "invoke_agent", attrs={"relate.review.outcome": "approve"})
    runs.append(run_doc(b.run, b)); labels[b.run] = {"M1": False, "M2": False, "M3": False, "M4": False}

    otlp = {"resourceSpans": [{
        "resource": {"attributes": [_kv("service.name", "relatetrace-fixture")]},
        "scopeSpans": [{"scope": {"name": "synthetic"},
                        "spans": [s for r in runs for s in r["spans"]]}],
    }]}
    return otlp, labels


M2_BASE_MS = 1_000_000
M2_RUNS = {
    "run-m2b-pos": [0, 1, 59, 61],
    "run-m2b-neg": [0, 1, 61],
}


def build_m2_window_fixture() -> tuple[dict, dict]:
    spans = []
    for run, offsets_s in M2_RUNS.items():
        for i, off in enumerate(offsets_s):
            start = M2_BASE_MS + off * 1000
            spans.append({
                "traceId": run,
                "spanId": f"{run}-s{i:02d}",
                "parentSpanId": "",
                "name": "execute_tool read_file",
                "kind": 1,
                "startTimeUnixNano": str(start * 1_000_000),
                "endTimeUnixNano": str((start + 500) * 1_000_000),
                "attributes": [
                    _kv("gen_ai.operation.name", "execute_tool"),
                    _kv("gen_ai.agent.name", "coder"),
                    _kv("relate.span.kind", "tool"),
                    _kv("relate.run.id", run),
                    _kv("gen_ai.tool.name", "read_file"),
                    _kv("gen_ai.tool.call.id", f"t{i}"),
                    _kv("gen_ai.tool.call.arguments", json.dumps({"path": "a.py"}, sort_keys=True)),
                    _kv("gen_ai.tool.call.result", "<file a.py bytes>"),
                ],
                "status": {"code": 1},
                "events": [],
            })
    otlp = {"resourceSpans": [{
        "resource": {"attributes": [_kv("service.name", "relatetrace-m2-boundary")]},
        "scopeSpans": [{"scope": {"name": "synthetic"}, "spans": spans}],
    }]}
    labels = {
        "run-m2b-pos": {
            "M2": True,
            "windows": [["run-m2b-pos-s00", "run-m2b-pos-s01", "run-m2b-pos-s02"],
                        ["run-m2b-pos-s01", "run-m2b-pos-s02", "run-m2b-pos-s03"]],
        },
        "run-m2b-neg": {"M2": False, "windows": []},
    }
    return otlp, labels


def write_json(out_dir, name, obj):
    with open(os.path.join(out_dir, name), "w", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default="fixtures")
    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    synthetic_otlp, synthetic_labels = build_synthetic_fixture()
    m2_otlp, m2_labels = build_m2_window_fixture()
    write_json(args.out_dir, "synthetic_runs.otlp.json", synthetic_otlp)
    write_json(args.out_dir, "synthetic_runs.labels.json", synthetic_labels)
    write_json(args.out_dir, "m2_window_boundary.otlp.json", m2_otlp)
    write_json(args.out_dir, "m2_window_boundary.labels.json", m2_labels)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
