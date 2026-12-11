"""Extract Who&When parquet rows into per-task JSON documents + labels.

The Who&When dataset (Zhang et al., ICML 2025) is AutoGen conversation
logs, not OTLP. Each row becomes one JSON document the who_when adapter
ingests; ground-truth labels go to a sidecar CSV the scorer reads. Labels
never enter the trace documents - that would leak the answer.
"""

import json
import sys
from pathlib import Path

import pandas as pd


def extract(parquet_path, out_dir, labels_rows, split):
    df = pd.read_parquet(parquet_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for _, row in df.iterrows():
        qid = row["question_ID"]
        history = [dict(m) for m in row["history"]]
        doc = {
            "format": "who_when_autogen/v1",
            "question_ID": qid,
            "run_key": f"{split}:{qid}",
            "split": split,
            "history": history,
        }
        path = out_dir / f"{split}-{qid[:16]}.json"
        path.write_text(json.dumps(doc, sort_keys=True), encoding="utf-8")
        labels_rows.append(
            {
                "split": split,
                "run_key": f"{split}:{qid}",
                "question_ID": qid,
                "file": path.name,
                "n_messages": len(history),
                "mistake_agent": row["mistake_agent"],
                "mistake_step": row["mistake_step"],
                "mistake_reason": str(row["mistake_reason"])[:500],
            }
        )
        written += 1
    return written


def main():
    base = Path("tests/fixtures/real_world")
    out_dir = base / "who_when_tasks"
    labels_rows = []
    n = 0
    n += extract(
        base / "who_when_algorithm_generated.parquet",
        out_dir,
        labels_rows,
        "algorithm_generated",
    )
    n += extract(
        base / "who_when_hand_crafted.parquet", out_dir, labels_rows, "hand_crafted"
    )
    labels = pd.DataFrame(labels_rows)
    labels.to_csv(base / "who_when_labels.csv", index=False)
    print(f"extracted {n} tasks, labels -> who_when_labels.csv")
    print(
        f"messages total: {labels['n_messages'].sum()}, "
        f"min {labels['n_messages'].min()}, max {labels['n_messages'].max()}, "
        f"mean {labels['n_messages'].mean():.1f}"
    )


if __name__ == "__main__":
    sys.exit(main())
