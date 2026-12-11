"""Large-tier validation: Exgentic agent-llm-traces-v2 (10,056 runs) through
the real adapter into one bulk-built store.

Memory discipline is the point of the design:
  - pyarrow row-group streaming, never whole-file frames
  - one run at a time through adapt() (the REAL otlp_openinference adapter)
  - canonical rows appended to CSV incrementally
  - ONE relate import at the end (Rust streaming bulk loader)
Peak memory stays bounded by a single run's spans, not the dataset.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import csv as csvmod

from relatetrace.adapters import adapt
from relatetrace.bulk import write_csvs
from scripts.validation.normalize_exgentic import kv, nano


def run_to_doc(row):
    """One exgentic run row -> small in-memory OTLP doc (few hundred KB)."""
    spans = []
    ordered = sorted(
        (dict(s) for s in row["spans"]), key=lambda s: str(s["start_time"])
    )
    for s in ordered:
        attrs = []
        for key, value in sorted((s.get("attributes") or {}).items()):
            item = kv(key, value)
            if item is not None:
                attrs.append(item)
        doc_span = {
            "traceId": str(s["trace_id"]),
            "spanId": str(s["span_id"]),
            "name": str(s.get("name") or ""),
            "startTimeUnixNano": nano(s["start_time"]),
            "endTimeUnixNano": nano(s["end_time"]),
            "attributes": attrs,
        }
        parent = s.get("parent_span_id")
        if parent:
            doc_span["parentSpanId"] = str(parent)
        status = s.get("status") or {}
        if status.get("code"):
            doc_span["status"] = {"code": int(status["code"])}
        spans.append(doc_span)
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": []},
                "scopeSpans": [{"scope": {}, "spans": spans}],
            }
        ]
    }


class CsvAppender:
    """Incremental CSV writer matching write_csvs' exact header contract."""

    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.handles = {}
        self.writers = {}
        # reuse write_csvs with one empty batch to learn exact headers
        probe = write_csvs(self.dir / "probe", [], [], [])
        self.headers = {}
        for key, path in probe.items():
            with open(path, encoding="utf-8") as fh:
                self.headers[key] = next(csvmod.reader(fh))

    def append(self, key, rows):
        if key not in self.writers:
            path = self.dir / f"{key}.csv"
            fh = open(path, "a", newline="", encoding="utf-8")
            self.handles[key] = fh
            self.writers[key] = csvmod.writer(fh)
            if path.stat().st_size == 0:
                self.writers[key].writerow(self.headers[key])
        for row in rows:
            self.writers[key].writerow(row)

    def close(self):
        for fh in self.handles.values():
            fh.close()


def main():
    in_dir = Path("tests/fixtures/real_world/exgentic")
    database = Path("/home/pauli/rt-large-store")
    csv_dir = Path("/home/pauli/rt-large-csv")
    if database.exists():
        print(
            "store exists - refusing (bulk builds new stores); rm /home/pauli/rt-large-store first"
        )
        return 1

    # phase 1: stream parquet -> adapter -> canonical rows -> CSV
    # To avoid reimplementing write_csvs' row shaping, batch-adapt rows in
    # memory and flush every N runs through the canonical csv writer logic.
    stats = {"runs": 0, "spans": 0, "adapter_errors": 0, "empty_runs": 0}
    labels_rows = []
    t0 = time.monotonic()
    buf_spans = []

    def flush_csvs(first=False):
        nonlocal buf_spans
        if not buf_spans:
            return
        mode = "write" if first else "append"
        write_csvs_streaming(csv_dir, buf_spans, mode)
        buf_spans = []

    first_flush = True
    for pq_path in sorted(in_dir.glob("*.parquet")):
        pf = pq.ParquetFile(pq_path)
        for batch in pf.iter_batches(batch_size=25):
            df = batch.to_pandas()
            for _, row in df.iterrows():
                if row["spans"] is None or len(row["spans"]) == 0:
                    stats["empty_runs"] += 1
                    continue
                labels_rows.append(
                    {
                        "run_key": str(row["run_id"]),
                        "harness": str(row["harness"]),
                        "benchmark": str(row["benchmark"]),
                        "success": bool(row["success"]),
                        "status": str(row["status"]),
                        "n_spans": len(row["spans"]),
                    }
                )
                try:
                    doc = run_to_doc(row)
                    rows, _claims, _constraints = adapt(
                        doc, adapter="otlp_openinference"
                    )
                    buf_spans.extend(rows)
                    stats["spans"] += len(rows)
                    stats["runs"] += 1
                except Exception:  # noqa: BLE001
                    stats["adapter_errors"] += 1
                if len(buf_spans) >= 1000:
                    flush_csvs(first_flush)
                    first_flush = False
                    print(
                        f"  {stats['runs']} runs, {stats['spans']} spans, "
                        f"{time.monotonic() - t0:.0f}s",
                        flush=True,
                    )
            del df
    flush_csvs(first_flush)
    stats["phase1_seconds"] = round(time.monotonic() - t0, 1)
    pd.DataFrame(labels_rows).to_csv(
        "tests/fixtures/real_world/exgentic_labels.csv", index=False
    )
    print("phase 1 (stream->adapter->csv):", json.dumps(stats), flush=True)

    # phase 2: one bulk import
    t0 = time.monotonic()
    command = ["relate", "import", "--database", str(database)]
    node_map = {
        "runs": "Run",
        "spans": "Span",
        "claims": "Claim",
        "constraints": "Constraint",
    }
    for csv_file in sorted(csv_dir.glob("*.csv")):
        stem = csv_file.stem
        if stem in node_map:
            command += ["--nodes", f"{node_map[stem]}={csv_file}"]
        elif stem.startswith("rel_"):
            command += ["--relationships", f"{stem[4:].upper()}={csv_file}"]
    print("import command args:", len(command), flush=True)
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    stats["import_seconds"] = round(time.monotonic() - t0, 1)
    stats["import_rc"] = result.returncode
    stats["import_tail"] = (result.stdout or result.stderr)[-400:]
    print(
        "phase 2 (relate import):",
        stats["import_seconds"],
        "s rc:",
        result.returncode,
        flush=True,
    )
    print(stats["import_tail"][-200:], flush=True)

    out = Path("results/validation/large_exgentic_report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(stats, indent=2, sort_keys=True))
    print(f"report -> {out}")
    return 0 if result.returncode == 0 else 1


def write_csvs_streaming(csv_dir, spans, mode):
    """Append canonical span rows in write_csvs' exact shape.
    Implemented by delegating to write_csvs once per flush into a scratch
    dir, then concatenating - keeps ONE definition of the CSV contract."""
    import shutil

    scratch = Path(csv_dir) / "scratch"
    if scratch.exists():
        shutil.rmtree(scratch)
    node_files, rel_files = write_csvs(scratch, spans, [], [])
    for key, path in {**node_files, **rel_files}.items():
        target = Path(csv_dir) / Path(path).name
        with open(path, encoding="utf-8") as src:
            lines = src.readlines()
        first_write = not target.exists()
        with open(target, "a", encoding="utf-8") as dst:
            for i, line in enumerate(lines):
                if i == 0 and not first_write:
                    continue  # skip repeated header on append
                dst.write(line)
    import shutil as sh

    sh.rmtree(scratch)


if __name__ == "__main__":
    sys.exit(main())
