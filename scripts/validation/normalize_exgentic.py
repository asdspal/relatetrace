"""Normalize Exgentic agent-llm-traces-v2 parquet rows into spec-compliant
OTLP/JSON. These spans are already close to spec (hex ids, parent linkage,
integer status codes); the conversions needed:
  1. ISO 8601 timestamps -> unix nano strings
  2. attribute dicts -> OTLP key/value lists; nested structures JSON-serialized
     (content-lossless); None values dropped (OTLP has no null attribute value -
     absence is the only faithful representation)
  3. resource_attributes folded into the resource, not per-span
Run-level ground truth (success/status/score) is NOT trace data - it goes to
a labels sidecar CSV and never enters the ingested documents.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd


def nano(iso):
    return str(int(datetime.fromisoformat(str(iso)).timestamp() * 1_000_000_000))


def kv(key, value):
    if value is None:
        return None
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    if isinstance(value, str):
        return {"key": key, "value": {"stringValue": value}}
    return {
        "key": key,
        "value": {"stringValue": json.dumps(value, sort_keys=True, default=str)},
    }


def normalize(in_dir, out_dir, labels_path, runs_per_file=200):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stats = {"runs": 0, "spans": 0, "files": 0, "skipped_empty": 0}
    labels_rows = []
    batch = []
    batch_count = 0

    def flush():
        nonlocal batch, batch_count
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
                                "value": {"stringValue": "exgentic"},
                            },
                            {
                                "key": "rt.normalizer",
                                "value": {"stringValue": "normalize_exgentic.py v1"},
                            },
                        ]
                    },
                    "scopeSpans": [{"scope": {}, "spans": batch}],
                }
            ]
        }
        path = out_dir / f"exgentic_{stats['files']:04d}.json"
        path.write_text(json.dumps(doc), encoding="utf-8")
        batch = []
        batch_count = 0

    for pq in sorted(Path(in_dir).glob("*.parquet")):
        df = pd.read_parquet(pq)
        for _, row in df.iterrows():
            spans = row["spans"]
            if spans is None or len(spans) == 0:
                stats["skipped_empty"] += 1
                continue
            stats["runs"] += 1
            batch_count += 1
            labels_rows.append(
                {
                    "run_key": str(row["run_id"]),
                    "session_id": str(row["session_id"]),
                    "harness": str(row["harness"]),
                    "benchmark": str(row["benchmark"]),
                    "success": bool(row["success"]),
                    "status": str(row["status"]),
                    "score": float(row["score"]) if row["score"] is not None else None,
                    "n_spans": len(spans),
                }
            )
            ordered = sorted(
                (dict(s) for s in spans), key=lambda s: str(s["start_time"])
            )
            for s in ordered:
                attrs = []
                for key, value in sorted((s.get("attributes") or {}).items()):
                    item = kv(key, value)
                    if item is not None:
                        attrs.append(item)
                span_doc = {
                    "traceId": str(s["trace_id"]),
                    "spanId": str(s["span_id"]),
                    "name": str(s.get("name") or ""),
                    "startTimeUnixNano": nano(s["start_time"]),
                    "endTimeUnixNano": nano(s["end_time"]),
                    "attributes": attrs,
                }
                parent = s.get("parent_span_id")
                if parent:
                    span_doc["parentSpanId"] = str(parent)
                status = s.get("status") or {}
                if status.get("code"):
                    span_doc["status"] = {"code": int(status["code"])}
                batch.append(span_doc)
                stats["spans"] += 1
            if batch_count >= runs_per_file:
                flush()
    flush()
    labels = pd.DataFrame(labels_rows)
    labels.to_csv(labels_path, index=False)
    stats["label_rows"] = len(labels_rows)
    print(json.dumps(stats))
    return stats


if __name__ == "__main__":
    sys.exit(
        0
        if normalize(
            "tests/fixtures/real_world/exgentic",
            "tests/fixtures/real_world/exgentic_normalized",
            "tests/fixtures/real_world/exgentic_labels.csv",
        )
        else 1
    )
