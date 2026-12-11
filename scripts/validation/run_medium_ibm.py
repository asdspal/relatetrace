"""Medium-tier validation: IBM lmcache-agentic-traces_Otel through the
strict otlp_openinference adapter. Measures ingest throughput, count
parity, store size, guardrail latency at ~25k real spans.
Memory discipline: one normalized file at a time, no dataset-wide loads.
"""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.store import driver


def store_size(path):
    total = 0
    for p in Path(path).rglob("*"):
        if p.is_file():
            total += p.stat().st_size
    return total


def main():
    norm_dir = Path("tests/fixtures/real_world/ibm_otel_normalized")
    files = sorted(norm_dir.glob("ibm_otel_*.json"))
    if not files:
        print("no normalized files - run normalize_ibm_otel.py first")
        return 1
    # source-of-truth span count from the normalized docs themselves,
    # accumulated file by file (never a full load)
    src_spans = 0
    src_traces = set()
    for path in files:
        doc = json.loads(path.read_text())
        for rs in doc["resourceSpans"]:
            for sc in rs["scopeSpans"]:
                for span in sc["spans"]:
                    src_spans += 1
                    src_traces.add(span["traceId"])
        del doc

    store = Path("/tmp/rt-medium-full-store")
    server = launch_relate(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt = driver()
    report = {
        "dataset": "ibm-research/lmcache-agentic-traces_Otel (CC-BY-NC-4.0)",
        "source_spans": src_spans,
        "source_traces": len(src_traces),
        "files": len(files),
        "ingest_errors": [],
    }
    try:
        t0 = time.monotonic()
        ingested = 0
        for i, path in enumerate(files):
            try:
                stats = ingest_file(str(path), bolt, adapter="otlp_openinference")
                ingested += stats["spans"]
            except Exception as exc:  # noqa: BLE001 - report, never hide
                report["ingest_errors"].append(
                    {"file": path.name, "error": str(exc)[:300]}
                )
            if (i + 1) % 5 == 0:
                print(
                    f"  {i + 1}/{len(files)} files, {ingested} spans, "
                    f"{time.monotonic() - t0:.0f}s",
                    flush=True,
                )
        ingest_s = time.monotonic() - t0
        report["ingest"] = {
            "spans": ingested,
            "seconds": round(ingest_s, 1),
            "spans_per_sec": round(ingested / max(ingest_s, 0.01), 1),
            "errors": len(report["ingest_errors"]),
        }
        with bolt.session() as s:
            report["store"] = {
                "spans": s.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"],
                "runs": s.run("MATCH (r:Run) RETURN count(r) AS n").single()["n"],
                "followed_by": s.run(
                    "MATCH ()-[r:FOLLOWED_BY]->() RETURN count(r) AS n"
                ).single()["n"],
                "child_of": s.run(
                    "MATCH ()-[r:CHILD_OF]->() RETURN count(r) AS n"
                ).single()["n"],
            }
        report["parity"] = (
            "EXACT" if report["store"]["spans"] == src_spans else "MISMATCH"
        )

        # guardrail-style scan latency at scale: full motif scan over all runs
        from relatetrace.motifs import RUN_LIST, scan_findings

        with bolt.session() as s:
            run_ids = [r["run_id"] for r in s.run(RUN_LIST)]
        t0 = time.monotonic()
        findings_total = 0
        for run_id in run_ids:
            findings_total += len(scan_findings(bolt, run_id))
        scan_s = time.monotonic() - t0
        report["motif_scan"] = {
            "runs": len(run_ids),
            "findings": findings_total,
            "seconds": round(scan_s, 1),
            "ms_per_run": round(1000 * scan_s / max(len(run_ids), 1), 1),
        }
    finally:
        bolt.close()
        server.stop()
    report["store_bytes"] = store_size(store)
    out = Path("results/validation/medium_ibm_report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report, indent=1))
    print(f"report -> {out}")


if __name__ == "__main__":
    sys.exit(main())
