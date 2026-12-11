"""Build the structural-store variant of the large Exgentic graph.

The ingest path intentionally mirrors run_large_exgentic.py: pyarrow row-group
streaming, the real otlp_openinference adapter, trace-id deduplication, and
referential closure that drops dangling parent references.  The one disclosed
transformation is payload externalization inside the canonical attrs JSON:
any attribute value whose serialized size is over 1 KiB is replaced by a
hash+byte-count reference.  The original payload bytes are never written to
the structural CSV/store.

For the shrinkage claim we also compute the exact byte count the unmodified
full-payload CSVs would have had.  This is a measurement only: those bytes are
serialized into a byte-counting sink, never materialized as a 36GB file.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import resource
import subprocess
import sys
import time
from collections import OrderedDict, defaultdict
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relatetrace.adapters import adapt
from relatetrace.bulk import SPAN_TYPES
from scripts.validation.run_large_exgentic import run_to_doc, write_csvs_streaming

ROOT = Path(__file__).resolve().parents[2]
IN_DIR = ROOT / "tests/fixtures/real_world/exgentic"
DATABASE = Path(os.environ.get("RT_STRUCTURAL_STORE", "/media/big/rt-structural-store"))
CSV_DIR = Path(os.environ.get("RT_STRUCTURAL_CSV", "/media/big/rt-structural-csv"))
OUT_PATH = ROOT / "results/validation/structural_store_report.json"
RELATE_BIN = os.environ.get(
    "RELATE_BIN", "/home/pauli/neo4j/relate/target/release/relate"
)
THRESHOLD_BYTES = 1024
BUILD_COMMAND = (
    "UV_CACHE_DIR=/tmp/uvcache uv run --with pyarrow --with pandas "
    "python -u scripts/validation/build_structural_store.py"
)


class ByteCountingSink:
    """file-like object that counts the exact UTF-8 bytes csv.writer emits."""

    def __init__(self):
        self.bytes = 0

    def write(self, text):
        self.bytes += len(text.encode("utf-8"))
        return len(text)


def measure_csv_part(headers_seen, filename, header, rows, per_file):
    counter = ByteCountingSink()
    writer = csv.writer(counter)
    if filename not in headers_seen:
        writer.writerow(header)
        headers_seen.add(filename)
    writer.writerows(rows)
    per_file[filename] += counter.bytes
    return counter.bytes


def props(row, columns):
    return ["" if row.get(col) is None else str(row[col]) for col in columns]


def measure_full_csv_bytes(spans, headers_seen, per_file):
    """Measure write_csvs' exact output shape without writing full payloads."""
    run_ids = list(OrderedDict((row["run_id"], None) for row in spans))
    measure_csv_part(
        headers_seen,
        "runs.csv",
        ["id:ID", "run_id:string"],
        [[rid, rid] for rid in run_ids],
        per_file,
    )

    span_cols = sorted(SPAN_TYPES)
    span_header = ["id:ID"] + [f"{col}:{SPAN_TYPES[col]}" for col in span_cols]
    span_rows = [
        [f"{row['run_id']}/{row['span_id']}"] + props(row, span_cols)
        for row in spans
    ]
    measure_csv_part(headers_seen, "spans.csv", span_header, span_rows, per_file)

    rels = {"CHILD_OF": [], "FOLLOWED_BY": []}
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
    for etype, pairs in rels.items():
        if pairs:
            measure_csv_part(
                headers_seen,
                f"rel_{etype.lower()}.csv",
                [":START_ID", ":END_ID"],
                pairs,
                per_file,
            )


def add_key_stats(target, key, original_bytes):
    item = target[key]
    item["values"] += 1
    item["original_bytes"] += original_bytes
    item["max_original_bytes"] = max(item["max_original_bytes"], original_bytes)


def externalize_attrs(rows, stats):
    """Replace oversized attrs values in-place with hash+size references."""
    for row in rows:
        attrs_text = row.get("attrs")
        if not attrs_text:
            stats["rows_without_attrs"] += 1
            continue
        stats["rows_with_attrs"] += 1
        stats["attrs_json_bytes_before"] += len(attrs_text.encode("utf-8"))
        attrs = json.loads(attrs_text)
        changed = False
        for key, value in attrs.items():
            stats["attribute_values_total"] += 1
            if isinstance(value, str):
                encoded = value.encode("utf-8")
                serialized_kind = "string"
            elif isinstance(value, (dict, list)):
                # Canonical OTLP normalization serializes nested values to strings,
                # so this path is defensive rather than expected.
                encoded = json.dumps(value, sort_keys=True).encode("utf-8")
                serialized_kind = f"json_{type(value).__name__}"
                stats["nonstring_container_values"] += 1
            else:
                stats["small_scalar_values"] += 1
                continue

            original_bytes = len(encoded)
            stats["attribute_value_bytes_before"] += original_bytes
            if original_bytes <= THRESHOLD_BYTES:
                stats["small_string_or_container_values"] += 1
                continue

            digest = hashlib.sha256(encoded).hexdigest()
            replacement = {
                "rt.externalized": {
                    "sha256": digest,
                    "bytes": original_bytes,
                }
            }
            attrs[key] = replacement
            changed = True
            stats["externalized_values"] += 1
            stats["externalized_original_bytes"] += original_bytes
            stats["externalized_reference_json_bytes"] += len(
                json.dumps(replacement, sort_keys=True).encode("utf-8")
            )
            stats["unique_payload_hashes_set"].add(digest)
            add_key_stats(stats["externalized_by_key"], key, original_bytes)
            kind_key = f"externalized_{serialized_kind}_values"
            stats[kind_key] = stats.get(kind_key, 0) + 1
            if len(stats["externalized_examples"]) < 10:
                stats["externalized_examples"].append(
                    {
                        "key": key,
                        "sha256": digest,
                        "bytes": original_bytes,
                        "run_id": row.get("run_id"),
                        "span_id": row.get("span_id"),
                    }
                )
        if changed:
            stats["rows_with_externalized_attrs"] += 1
        row["attrs"] = json.dumps(attrs, sort_keys=True) if attrs else None
        stats["attrs_json_bytes_after"] += len((row["attrs"] or "").encode("utf-8"))


def directory_bytes(path):
    return sum(
        item.stat().st_size for item in Path(path).rglob("*") if item.is_file()
    )


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def finalize_externalization_stats(stats):
    out = {
        key: value
        for key, value in stats.items()
        if key not in {"unique_payload_hashes_set", "externalized_by_key"}
    }
    out["unique_payload_hashes"] = len(stats["unique_payload_hashes_set"])
    out["externalized_by_key"] = {
        key: stats["externalized_by_key"][key]
        for key in sorted(stats["externalized_by_key"])
    }
    out["threshold_bytes"] = THRESHOLD_BYTES
    out["size_semantics"] = (
        "bytes is the UTF-8 byte length of the canonical string value; nested containers "
        "would use their sorted JSON serialization, but canonical Exgentic attrs are already strings"
    )
    out["reference_contract"] = {
        "replacement": {"rt.externalized": {"sha256": "<hex>", "bytes": "<integer>"}},
        "payload_blobs_written": False,
        "note": (
            "the structural store carries content references only; this test does not build "
            "a payload blob service because structural analytics are the claim under test"
        ),
    }
    return out


def new_externalization_stats():
    return {
        "rows_with_attrs": 0,
        "rows_without_attrs": 0,
        "rows_with_externalized_attrs": 0,
        "attribute_values_total": 0,
        "small_scalar_values": 0,
        "small_string_or_container_values": 0,
        "nonstring_container_values": 0,
        "attrs_json_bytes_before": 0,
        "attrs_json_bytes_after": 0,
        "attribute_value_bytes_before": 0,
        "externalized_values": 0,
        "externalized_original_bytes": 0,
        "externalized_reference_json_bytes": 0,
        "externalized_examples": [],
        "unique_payload_hashes_set": set(),
        "externalized_by_key": defaultdict(
            lambda: {"values": 0, "original_bytes": 0, "max_original_bytes": 0}
        ),
    }


def main():
    build_started_at = datetime.now(UTC).isoformat()
    if DATABASE.exists():
        print(f"store exists - refusing: {DATABASE}", flush=True)
        return 1
    if CSV_DIR.exists() and any(CSV_DIR.iterdir()):
        print(f"csv directory exists and is non-empty - refusing: {CSV_DIR}", flush=True)
        return 1
    CSV_DIR.mkdir(parents=True, exist_ok=True)

    stats = {
        "runs": 0,
        "spans": 0,
        "adapter_errors": 0,
        "empty_runs": 0,
        "duplicate_traces": 0,
        "dangling_parents_dropped": 0,
    }
    externalization = new_externalization_stats()
    full_csv_per_file = defaultdict(int)
    full_csv_headers_seen = set()
    t0 = time.monotonic()
    buf_spans = []
    first_flush = True

    def flush_csvs():
        nonlocal buf_spans, first_flush
        if not buf_spans:
            return
        measure_full_csv_bytes(buf_spans, full_csv_headers_seen, full_csv_per_file)
        externalize_attrs(buf_spans, externalization)
        write_csvs_streaming(CSV_DIR, buf_spans, "write" if first_flush else "append")
        buf_spans = []
        first_flush = False

    seen_traces = set()
    for pq_path in sorted(IN_DIR.glob("*.parquet")):
        pf = pq.ParquetFile(pq_path)
        for batch in pf.iter_batches(batch_size=25):
            df = batch.to_pandas()
            for _, row in df.iterrows():
                if row["spans"] is None or len(row["spans"]) == 0:
                    stats["empty_runs"] += 1
                    continue
                dedup_key = str(dict(row["spans"][0])["trace_id"])
                if dedup_key in seen_traces:
                    stats["duplicate_traces"] += 1
                    continue
                seen_traces.add(dedup_key)
                try:
                    doc = run_to_doc(row)
                    rows, _claims, _constraints = adapt(
                        doc, adapter="otlp_openinference"
                    )
                    present = {r["span_id"] for r in rows}
                    for r in rows:
                        if r.get("parent") and r["parent"] not in present:
                            r["parent"] = None
                            stats["dangling_parents_dropped"] += 1
                    buf_spans.extend(rows)
                    stats["spans"] += len(rows)
                    stats["runs"] += 1
                except Exception:  # noqa: BLE001
                    stats["adapter_errors"] += 1
                if len(buf_spans) >= 1000:
                    flush_csvs()
                    print(
                        f"  {stats['runs']} runs, {stats['spans']} spans, "
                        f"{time.monotonic() - t0:.0f}s",
                        flush=True,
                    )
            del df
    flush_csvs()
    stats["phase1_seconds"] = round(time.monotonic() - t0, 1)
    print("phase 1 (stream->adapter->externalize->csv):", json.dumps(stats), flush=True)

    csv_files = sorted(CSV_DIR.glob("*.csv"))
    structural_csv_bytes = sum(path.stat().st_size for path in csv_files)
    full_csv_bytes = sum(full_csv_per_file.values())

    command = [RELATE_BIN, "import", "--database", str(DATABASE)]
    node_map = {
        "runs": "Run",
        "spans": "Span",
        "claims": "Claim",
        "constraints": "Constraint",
    }
    for csv_file in csv_files:
        stem = csv_file.stem
        if stem in node_map:
            command += ["--nodes", f"{node_map[stem]}={csv_file}"]
        elif stem.startswith("rel_"):
            command += ["--relationships", f"{stem[4:].upper()}={csv_file}"]
    t1 = time.monotonic()
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    import_seconds = round(time.monotonic() - t1, 1)
    stats["import_seconds"] = import_seconds
    stats["import_rc"] = result.returncode
    stats["import_tail"] = (result.stdout or result.stderr)[-4000:]
    print(
        "phase 2 (relate import):",
        import_seconds,
        "s rc:",
        result.returncode,
        flush=True,
    )

    store_bytes = directory_bytes(DATABASE) if DATABASE.exists() else None
    report = {
        "dataset": "Exgentic/agent-llm-traces-v2",
        "started_at": build_started_at,
        "finished_at": datetime.now(UTC).isoformat(),
        "build_command": BUILD_COMMAND,
        "relate_bin": RELATE_BIN,
        "paths": {
            "input_dir": str(IN_DIR),
            "database": str(DATABASE),
            "csv_dir": str(CSV_DIR),
        },
        "architecture_transformation": finalize_externalization_stats(externalization),
        "ingest": stats,
        "csv_measurement": {
            "structural_csv_bytes": structural_csv_bytes,
            "structural_csv_files": {
                path.name: {
                    "bytes": path.stat().st_size,
                    "sha256": file_sha256(path),
                }
                for path in csv_files
            },
            "full_payload_csv_bytes_exact_recomputed": full_csv_bytes,
            "full_payload_csv_bytes_by_file_exact_recomputed": dict(
                sorted(full_csv_per_file.items())
            ),
            "full_payload_csv_measurement_method": (
                "same canonical rows and csv.writer shape as write_csvs_streaming, serialized "
                "into a UTF-8 byte-counting sink before externalization; payload bytes never written"
            ),
            "published_rounded_full_csv_baseline_bytes": 36_300_000_000,
        },
        "store_measurement": {
            "structural_store_bytes": store_bytes,
            "full_store_bytes_measured_existing": directory_bytes(
                "/media/big/rt-large-store"
            ),
        },
        "elapsed_seconds": round(time.monotonic() - t0, 1),
        "peak_rss_bytes_python_process": resource.getrusage(
            resource.RUSAGE_SELF
        ).ru_maxrss
        * 1024,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(report, indent=2, sort_keys=True, default=str))
    print(json.dumps(report["csv_measurement"], indent=2, sort_keys=True))
    print(f"report -> {OUT_PATH}", flush=True)
    return 0 if result.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
