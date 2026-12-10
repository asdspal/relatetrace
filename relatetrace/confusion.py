"""Confusion table generation from findings and labels."""
from __future__ import annotations

CAUTION = (
    "caveat: the labeled fixture validates query logic and mapping, "
    "not real-world precision"
)


def confusion(findings, labels):
    table = {}
    for motif in ("M1", "M2", "M3", "M4"):
        tp = fp = tn = fn = 0
        for run_id, truth_row in labels.items():
            predicted = bool(findings[run_id][motif])
            truth = bool(truth_row[motif])
            if predicted and truth:
                tp += 1
            elif predicted and not truth:
                fp += 1
            elif not predicted and truth:
                fn += 1
            else:
                tn += 1
        table[motif] = {"tp": tp, "fp": fp, "tn": tn, "fn": fn}
    return table


def render_table(table):
    lines = ["motif  TP  FP  TN  FN"]
    for motif in sorted(table):
        row = table[motif]
        lines.append(
            f"{motif}    {row['tp']}   {row['fp']}   {row['tn']}   {row['fn']}"
        )
    lines.append(CAUTION)
    return "\n".join(lines)
