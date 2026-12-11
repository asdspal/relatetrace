"""Normalize the IBM lmcache-agentic-traces_Otel dataset into spec-compliant
OTLP/JSON, so the strict otlp_openinference adapter ingests it unchanged.

The dataset is *labeled* OTel but diverges from the OTLP/JSON spec in four
ways - each normalization is documented here and counted in the report:
  1. ids are arbitrary strings, not hex     -> sha256-truncated hex, original preserved in attrs
  2. ISO 8601 timestamps, not unix nanos    -> converted
  3. attribute values may be nested objects -> JSON-serialized into stringValue (content-lossless)
  4. spans carry no status/parent           -> absent stays absent (UNSET, flat)
Spans are emitted in start_time order within each trace; the FOLLOWED_BY
chain the ingest derives from document order then means temporal order.
"""

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path


def hex_id(text, length):
    return hashlib.sha256(text.encode()).hexdigest()[:length]


def nano(iso):
    dt = datetime.fromisoformat(iso)
    return str(int(dt.timestamp() * 1_000_000_000))


def kv(key, value):
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if isinstance(value, str):
        return {"key": key, "value": {"stringValue": value}}
    return {"key": key, "value": {"stringValue": json.dumps(value, sort_keys=True)}}


def normalize(in_path, out_dir, traces_per_file=25):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {"traces": 0, "spans": 0, "files": 0, "span_id_collisions": 0}
    batch, batch_spans = [], 0
    seen_span_ids = {}

    def flush():
        nonlocal batch, batch_spans
        if not batch:
            return
        stats["files"] += 1
        doc = {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {
                                "key": "service.name",
                                "value": {"stringValue": "ibm-lmcache-agentic"},
                            },
                            {
                                "key": "rt.normalizer",
                                "value": {"stringValue": "normalize_ibm_otel.py v1"},
                            },
                        ]
                    },
                    "scopeSpans": [{"scope": {}, "spans": batch}],
                }
            ]
        }
        # one resourceSpans entry per file is wrong for multi-trace batches:
        # spans carry their own traceIds, so a single bucket is fine.
        path = out_dir / f"ibm_otel_{stats['files']:04d}.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        batch, batch_spans = [], 0

    with open(in_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            trace = json.loads(line)
            tid = trace["trace_id"]
            hex_tid = hex_id(tid, 32)
            stats["traces"] += 1
            spans = sorted(trace["spans"], key=lambda s: s["start_time"])
            for span in spans:
                hex_sid = hex_id(span["span_id"], 16)
                prior = seen_span_ids.get(hex_sid)
                if prior is not None and prior != span["span_id"]:
                    stats["span_id_collisions"] += 1
                seen_span_ids[hex_sid] = span["span_id"]
                attrs = [
                    kv("rt.original.span_id", span["span_id"]),
                    kv("rt.original.trace_id", tid),
                ]
                for key, value in sorted(span.get("attributes", {}).items()):
                    attrs.append(kv(key, value))
                batch.append(
                    {
                        "traceId": hex_tid,
                        "spanId": hex_sid,
                        "name": span["span_id"].rsplit("-", 1)[-1],
                        "startTimeUnixNano": nano(span["start_time"]),
                        "endTimeUnixNano": nano(span["end_time"]),
                        "attributes": attrs,
                    }
                )
                batch_spans += 1
                stats["spans"] += 1
            if (
                batch_spans >= traces_per_file * 40
                or len({s["traceId"] for s in batch}) >= traces_per_file
            ):
                flush()
    flush()
    print(json.dumps(stats))
    return stats


if __name__ == "__main__":
    sys.exit(
        0
        if normalize(
            "tests/fixtures/real_world/ibm_otel_traces.jsonl",
            "tests/fixtures/real_world/ibm_otel_normalized",
        )
        else 1
    )
