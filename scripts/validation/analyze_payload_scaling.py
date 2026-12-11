"""Measure cumulative-input payload scaling from structural-store size references.

The structural store discards payload content but preserves original byte counts.
That is enough to test the architectural scaling mechanism without reading any
message payload. Input-message size is reconstructed exactly for each span:
externalized values use rt.externalized.bytes; small inline strings use their
UTF-8 length.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPANS_CSV = Path("/media/big/rt-structural-csv/spans.csv")
LABELS_CSV = ROOT / "tests/fixtures/real_world/exgentic_labels.csv"
OUT_PATH = ROOT / "results/validation/payload_scaling.json"


def pearson_and_slope(xs, ys):
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    var_y = sum((y - mean_y) ** 2 for y in ys)
    slope = cov / var_x if var_x else None
    corr = cov / math.sqrt(var_x * var_y) if var_x and var_y else None
    return corr, slope


def power_law_fit(pairs):
    if len(pairs) < 10:
        return None
    log_x = [math.log(n) for n, _ in pairs]
    log_y = [math.log(total) for _, total in pairs]
    mean_x = sum(log_x) / len(log_x)
    mean_y = sum(log_y) / len(log_y)
    denominator = sum((x - mean_x) ** 2 for x in log_x)
    if not denominator:
        return None
    beta = sum((x - mean_x) * (y - mean_y) for x, y in zip(log_x, log_y, strict=True)) / denominator
    alpha = mean_y - beta * mean_x
    predicted = [alpha + beta * x for x in log_x]
    residual = sum((y - p) ** 2 for y, p in zip(log_y, predicted, strict=True))
    total = sum((y - mean_y) ** 2 for y in log_y)
    return {
        "exponent_beta": round(beta, 4),
        "r_squared_log_log": round(1 - residual / total, 4) if total else None,
        "runs": len(pairs),
    }


def quantiles(values):
    values = sorted(values)
    if not values:
        return {}
    def percentile(p):
        index = (len(values) - 1) * p
        lower = math.floor(index)
        upper = math.ceil(index)
        if lower == upper:
            return values[lower]
        return values[lower] + (values[upper] - values[lower]) * (index - lower)
    return {
        "p25": percentile(0.25),
        "median": percentile(0.5),
        "p75": percentile(0.75),
        "p90": percentile(0.9),
    }


def main():
    csv.field_size_limit(sys.maxsize)
    labels = {}
    with open(LABELS_CSV, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            labels[row["session_id"].rsplit("_", 1)[-1]] = row["benchmark"]

    runs = {}
    span_stats = {
        "spans": 0,
        "spans_with_input_messages": 0,
        "externalized_input_messages": 0,
        "inline_input_messages": 0,
        "input_message_original_bytes_total": 0,
    }
    with open(SPANS_CSV, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row_index, row in enumerate(reader):
            span_stats["spans"] += 1
            attrs = json.loads(row["attrs:string"]) if row.get("attrs:string") else {}
            value = attrs.get("gen_ai.input.messages")
            size = None
            externalized = False
            if isinstance(value, str):
                size = len(value.encode("utf-8"))
                span_stats["inline_input_messages"] += 1
            elif isinstance(value, dict) and "rt.externalized" in value:
                size = int(value["rt.externalized"]["bytes"])
                externalized = True
                span_stats["externalized_input_messages"] += 1
            if size is not None:
                span_stats["spans_with_input_messages"] += 1
                span_stats["input_message_original_bytes_total"] += size
            run_id = row["run_id:string"]
            runs.setdefault(
                run_id,
                {
                    "conversation_id": attrs.get("gen_ai.conversation.id"),
                    "rows": [],
                },
            )["rows"].append(
                {
                    "started_ms": int(row["started_ms:int"]),
                    "row_index": row_index,
                    "size": size,
                    "externalized": externalized,
                }
            )

    run_metrics = []
    incomplete_runs = 0
    short_runs = 0
    for run_id, info in runs.items():
        rows = sorted(info["rows"], key=lambda item: (item["started_ms"], item["row_index"]))
        sizes = [item["size"] for item in rows]
        n_spans = len(sizes)
        if n_spans < 3:
            short_runs += 1
            continue
        if not all(size is not None for size in sizes):
            incomplete_runs += 1
            continue
        positions = list(range(1, n_spans + 1))
        corr, slope = pearson_and_slope(positions, sizes)
        run_metrics.append(
            {
                "run_id": run_id,
                "benchmark": labels.get(info["conversation_id"], "<missing>"),
                "n_spans": n_spans,
                "total_input_bytes": sum(sizes),
                "corr": corr,
                "r_squared": corr * corr if corr is not None else None,
                "slope_bytes_per_position": slope,
                "final_input_bytes": sizes[-1],
                "externalized_input_messages": sum(item["externalized"] for item in rows),
            }
        )

    def subset_stats(min_spans):
        subset = [item for item in run_metrics if item["n_spans"] >= min_spans]
        correlations = [item["corr"] for item in subset if item["corr"] is not None]
        r_squared = [item["r_squared"] for item in subset if item["r_squared"] is not None]
        slopes = [
            item["slope_bytes_per_position"]
            for item in subset
            if item["slope_bytes_per_position"] is not None
        ]
        return {
            "min_spans": min_spans,
            "runs": len(subset),
            "median_n_spans": statistics.median(item["n_spans"] for item in subset) if subset else None,
            "pearson_correlation": quantiles(correlations),
            "r_squared": quantiles(r_squared),
            "positive_slope_fraction": round(
                sum((item["slope_bytes_per_position"] or 0) > 0 for item in subset)
                / max(len(subset), 1),
                4,
            ),
            "corr_gt_0_8_fraction": round(
                sum(value > 0.8 for value in correlations) / max(len(correlations), 1), 4
            ),
            "slope_bytes_per_position": quantiles(slopes),
        }

    within_run = {
        "method": (
            "for each run with at least three spans, regress reconstructed gen_ai.input.messages "
            "byte size on 1-based span position ordered by started_ms/ingestion order"
        ),
        "by_minimum_run_length": [subset_stats(n) for n in (3, 5, 10, 20, 50, 100)],
    }

    pairs_all = [
        (item["n_spans"], item["total_input_bytes"])
        for item in run_metrics
        if item["total_input_bytes"] > 0
    ]
    by_benchmark = {}
    for benchmark in sorted({item["benchmark"] for item in run_metrics}):
        pairs = [
            (item["n_spans"], item["total_input_bytes"])
            for item in run_metrics
            if item["benchmark"] == benchmark
            and item["n_spans"] >= 10
            and item["total_input_bytes"] > 0
        ]
        by_benchmark[benchmark] = power_law_fit(pairs)

    cross_run = {
        "method": (
            "unweighted log(total reconstructed input-message bytes) versus log(span count) "
            "across runs; reported as descriptive finite-range evidence, not as a proof of asymptotic order"
        ),
        "overall_min_3_spans": power_law_fit(pairs_all),
        "by_benchmark_min_10_spans": by_benchmark,
        "interpretation_caution": (
            "cross-run exponents are confounded by benchmark mixture, initial-prompt intercepts, "
            "finite run lengths, truncation/windowing, and variation in bytes produced per step; "
            "within-run cumulative growth is the direct test of the mechanism"
        ),
    }

    largest = sorted(run_metrics, key=lambda item: item["n_spans"], reverse=True)[:5]
    report = {
        "dataset": "Exgentic/agent-llm-traces-v2 structural-store payload-size references",
        "created_at": datetime.now(UTC).isoformat(),
        "inputs": {"spans_csv": str(SPANS_CSV), "labels_csv": str(LABELS_CSV)},
        "span_stats": span_stats,
        "run_coverage": {
            "runs_total": len(runs),
            "runs_in_within_run_regression": len(run_metrics),
            "runs_under_three_spans": short_runs,
            "runs_with_incomplete_input_message_sizes": incomplete_runs,
            "label_coverage": {
                "missing_benchmark_labels": sum(
                    item["benchmark"] == "<missing>" for item in run_metrics
                )
            },
        },
        "within_run_scaling": within_run,
        "cross_run_power_law": cross_run,
        "largest_runs": [
            {
                key: (
                    round(value, 4)
                    if isinstance(value, float)
                    else value
                )
                for key, value in item.items()
                if key != "run_id"
            }
            for item in largest
        ],
        "architectural_interpretation": {
            "mechanism": (
                "if input-history size grows approximately as intercept + increment*position, "
                "then storing that history in every span makes total session storage "
                "intercept*n + increment*n(n+1)/2, which has a quadratic component"
            ),
            "supported": (
                "median within-run correlation is near one and positive slopes dominate, especially "
                "for runs with at least 20 spans"
            ),
            "qualified": (
                "the corpus does not justify claiming an exact fitted exponent of 2.0 across "
                "heterogeneous finite sessions; quadratic is the architectural asymptotic mechanism, "
                "not a clean empirical exponent estimate"
            ),
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report["within_run_scaling"]["by_minimum_run_length"], indent=2))
    print(f"report -> {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
