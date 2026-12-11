"""Who&When validation: ingest real labeled failure logs, scan motifs,
score against ground truth. Honest-report contract (specs.md S5):
negative results are reported, never omitted.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import os

from conftest import launch_relate

from relatetrace.ingest import ingest_file
from relatetrace.motifs import scan_findings
from relatetrace.store import driver


def main():
    base = Path("tests/fixtures/real_world")
    out_dir = Path("results/validation")
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = pd.read_csv(base / "who_when_labels.csv")
    tasks = sorted((base / "who_when_tasks").glob("*.json"))

    server = launch_relate(Path("/tmp/rt-whowhen-store"))
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt = driver()
    report = {
        "dataset": "Who&When (Zhang et al., ICML 2025)",
        "tasks": len(tasks),
        "ingest_errors": [],
        "per_task": [],
    }
    try:
        t0 = time.monotonic()
        total_spans = 0
        for path in tasks:
            try:
                stats = ingest_file(str(path), bolt, adapter="who_when")
                total_spans += stats["spans"]
            except Exception as exc:  # noqa: BLE001 - report every failure, never hide one
                report["ingest_errors"].append(
                    {"file": path.name, "error": str(exc)[:300]}
                )
        ingest_s = time.monotonic() - t0
        report["ingest"] = {
            "spans": total_spans,
            "seconds": round(ingest_s, 2),
            "errors": len(report["ingest_errors"]),
        }

        # motif scan per run
        t0 = time.monotonic()
        label_by_qid = {row["run_key"]: row for _, row in labels.iterrows()}
        motif_counts = Counter()
        tasks_with_any_finding = 0
        agent_hits = step_hits = scored = 0
        for path in tasks:
            doc = json.loads(path.read_text())
            qid = doc.get("run_key") or doc["question_ID"]
            try:
                findings = scan_findings(bolt, qid)
            except Exception as exc:  # noqa: BLE001
                report["per_task"].append({"qid": qid, "scan_error": str(exc)[:200]})
                continue
            label = label_by_qid.get(qid)
            for f in findings:
                motif_counts[f["motif"]] += 1
            if findings:
                tasks_with_any_finding += 1
            # scoring: does any finding's evidence touch the labeled agent/step?
            hit_agent = hit_step = False
            for f in findings:
                for span_id in f.get("spans", []) or []:
                    try:
                        idx = int(str(span_id).rsplit("-", 1)[1])
                    except (ValueError, IndexError):
                        continue
                    if idx < len(doc["history"]):
                        agent = doc["history"][idx].get("name")
                        if label is not None and agent == label["mistake_agent"]:
                            hit_agent = True
                        if label is not None and idx == int(label["mistake_step"]):
                            hit_step = True
            if label is not None:
                scored += 1
                agent_hits += hit_agent
                step_hits += hit_step
            report["per_task"].append(
                {
                    "qid": qid,
                    "n_messages": len(doc["history"]),
                    "findings": [
                        {"motif": f["motif"], "spans": f.get("spans")} for f in findings
                    ],
                    "mistake_agent": None if label is None else label["mistake_agent"],
                    "mistake_step": None
                    if label is None
                    else int(label["mistake_step"]),
                    "hit_agent": hit_agent,
                    "hit_step": hit_step,
                }
            )
        scan_s = time.monotonic() - t0
        report["scan"] = {"seconds": round(scan_s, 2)}
        report["results"] = {
            "motif_counts": dict(motif_counts),
            "tasks_with_any_finding": tasks_with_any_finding,
            "tasks_scored": scored,
            "agent_attribution_hits": agent_hits,
            "step_attribution_hits": step_hits,
        }
    finally:
        bolt.close()
        server.stop()
    out = out_dir / "who_when_report.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps({k: report[k] for k in ("ingest", "scan", "results")}, indent=1))
    print(f"report -> {out}")


if __name__ == "__main__":
    sys.exit(main())
