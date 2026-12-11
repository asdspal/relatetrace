"""Memory-safe failure-signature analysis over the large store's parquet
checkpoint. The store is read directly as data: no server open, no CSV
rebuild, and never a scan of the huge attrs/properties text columns.

Requires duckdb. Run from the repository root.
"""

import json
import resource
import sys
import time
from pathlib import Path

import duckdb

STORE = Path("/media/big/rt-large-store")
SOURCE = Path("tests/fixtures/real_world/exgentic")
OUT = Path("results/validation/failure_signatures.json")


def parquet_list(paths):
    return "[" + ",".join("'" + str(p).replace("'", "''") + "'" for p in paths) + "]"


def fetch_dicts(rel):
    cols = [d[0] for d in rel.description]
    return [dict(zip(cols, row)) for row in rel.fetchall()]


def rate_rows(rows, feature):
    with_feature = [row for row in rows if row.get(feature, 0) > 0]
    without = [row for row in rows if row.get(feature, 0) == 0]
    if len(with_feature) < 30:
        return {"skipped": f"only {len(with_feature)} runs have it - too few"}

    def failure_rate(part):
        if not part:
            return None
        return round(sum(not row["success"] for row in part) / len(part), 4)

    rate_with = failure_rate(with_feature)
    rate_without = failure_rate(without)
    ratio = None
    if rate_without:
        ratio = round(rate_with / rate_without, 2)
    return {
        "runs_with": len(with_feature),
        "runs_without": len(without),
        "failure_rate_with": rate_with,
        "failure_rate_without": rate_without,
        "rate_ratio": ratio,
    }


def mean(rows, feature):
    if not rows:
        return None
    return round(sum(row.get(feature, 0) for row in rows) / len(rows), 2)


def summarize(rows):
    failed = [row for row in rows if not row["success"]]
    out = {
        "n_runs": len(rows),
        "n_failed": len(failed),
        "baseline_failure_rate": round(len(failed) / max(len(rows), 1), 4),
    }
    for feature in (
        "error_spans",
        "repeated_tool_calls",
        "immediate_retries",
        "error_adjacent_tools",
    ):
        out[feature] = rate_rows(rows, feature)
    for feature in ("span_count", "chain_edges", "hierarchy_edges"):
        out[f"{feature}_failed_mean"] = mean(failed, feature)
        out[f"{feature}_success_mean"] = mean(
            [row for row in rows if row["success"]], feature
        )
    return out


def main():
    started = time.monotonic()
    node_files = sorted((STORE / "nodes").glob("*.parquet"))
    rel_files = sorted((STORE / "relationships").glob("*.parquet"))
    source_files = sorted(SOURCE.glob("*.parquet"))
    if not node_files or not rel_files or not source_files:
        print("missing store parquet parts or exgentic source parquet files")
        return 1

    con = duckdb.connect()
    con.execute("set threads=1")
    con.execute("set memory_limit='2GB'")
    source_list = parquet_list(source_files)
    node_list = parquet_list(node_files)
    rel_list = parquet_list(rel_files)
    timings = {}

    t0 = time.monotonic()
    con.execute(
        f"""
        create temp table src_spans as
        select session_id, run_id as exgentic_run_id, harness, benchmark, success,
               status as run_status, score,
               s.trace_id as trace_id, s.span_id as span_id,
               s.trace_id || '/' || s.span_id as canon_id,
               s.name as name,
               case s.status.code when 1 then 'OK' when 2 then 'ERROR' else 'UNSET' end as status,
               s.attributes."error.type" as error_type
        from read_parquet({source_list}), unnest(spans) as t(s)
        """
    )
    timings["source_scan_seconds"] = round(time.monotonic() - t0, 2)

    t0 = time.monotonic()
    con.execute(
        f"""
        create temp table store_spans as
        select id, p_id as canon_id, p_run_id as run_id, p_span_id as span_id,
               p_name as store_name, p_status as store_status,
               p_error_type as store_error_type
        from read_parquet({node_list}, union_by_name=true)
        where labels=['Span']
        """
    )
    con.execute(
        f"""
        create temp table store_rels as
        select start_id, end_id, type
        from read_parquet({rel_list}, union_by_name=true)
        """
    )
    timings["store_small_column_scan_seconds"] = round(time.monotonic() - t0, 2)

    t0 = time.monotonic()
    con.execute(
        """
        create temp table spans as
        select st.id, st.canon_id, st.run_id, st.span_id,
               coalesce(st.store_name, src.name) as name,
               coalesce(st.store_status, src.status) as status,
               coalesce(st.store_error_type, src.error_type) as error_type
        from store_spans st
        join src_spans src on st.canon_id = src.canon_id
        """
    )
    con.execute(
        """
        create temp table trace_labels as
        select trace_id as run_id,
               any_value(session_id) as session_id,
               any_value(exgentic_run_id) as exgentic_run_id,
               any_value(harness) as harness,
               any_value(benchmark) as benchmark,
               any_value(success) as success,
               any_value(run_status) as run_status,
               any_value(score) as score
        from src_spans
        group by trace_id
        """
    )
    con.execute(
        """
        create temp table span_features as
        select run_id,
               count(*) as span_count,
               count(*) filter (status = 'ERROR') as error_spans
        from spans
        group by run_id
        """
    )
    con.execute(
        """
        create temp table edge_features as
        select a.run_id,
               count(*) as chain_edges,
               count(*) filter (a.name = b.name and a.name is not null) as immediate_retries,
               count(*) filter (b.status = 'ERROR') as error_adjacent_tools
        from store_rels r
        join spans a on r.start_id = a.id
        join spans b on r.end_id = b.id
        where r.type = 'FOLLOWED_BY'
        group by a.run_id
        """
    )
    con.execute(
        """
        create temp table hierarchy_features as
        select a.run_id, count(*) as hierarchy_edges
        from store_rels r
        join spans a on r.start_id = a.id
        where r.type = 'CHILD_OF'
        group by a.run_id
        """
    )
    rows = fetch_dicts(
        con.sql(
            """
            select l.run_id, l.session_id, l.exgentic_run_id, l.harness, l.benchmark,
                   l.success, l.run_status, l.score,
                   coalesce(f.span_count, 0) as span_count,
                   coalesce(f.error_spans, 0) as error_spans,
                   coalesce(e.chain_edges, 0) as chain_edges,
                   coalesce(e.immediate_retries, 0) as immediate_retries,
                   coalesce(e.error_adjacent_tools, 0) as error_adjacent_tools,
                   coalesce(h.hierarchy_edges, 0) as hierarchy_edges,
                   0 as repeated_tool_calls
            from trace_labels l
            left join span_features f using (run_id)
            left join edge_features e using (run_id)
            left join hierarchy_features h using (run_id)
            """
        )
    )
    timings["feature_query_seconds"] = round(time.monotonic() - t0, 2)

    counts = {}
    for name, query in {
        "source_spans": "select count(*) from src_spans",
        "source_traces": "select count(distinct trace_id) from src_spans",
        "source_sessions": "select count(distinct session_id) from src_spans",
        "store_spans": "select count(*) from store_spans",
        "store_span_traces": "select count(distinct run_id) from store_spans",
        "joined_spans": "select count(*) from spans",
        "relationships": "select count(*) from store_rels",
        "followed_by": "select count(*) from store_rels where type='FOLLOWED_BY'",
        "child_of": "select count(*) from store_rels where type='CHILD_OF'",
    }.items():
        counts[name] = con.sql(query).fetchall()[0][0]
    counts["multi_trace_sessions"] = con.sql(
        """
        select count(*) from (
          select session_id from src_spans group by session_id
          having count(distinct trace_id) > 1
        )
        """
    ).fetchall()[0][0]
    counts["missing_store_status_backfilled"] = con.sql(
        "select count(*) from store_spans where store_status is null"
    ).fetchall()[0][0]
    counts["status_mismatches"] = con.sql(
        """
        select count(*) from store_spans st join src_spans src on st.canon_id = src.canon_id
        where st.store_status is not null and st.store_status <> src.status
        """
    ).fetchall()[0][0]
    counts["name_mismatches"] = con.sql(
        """
        select count(*) from store_spans st join src_spans src on st.canon_id = src.canon_id
        where st.store_name is not null and st.store_name <> src.name
        """
    ).fetchall()[0][0]
    counts["label_joined_runs"] = len(rows)
    counts["label_join_rate"] = 1.0 if len(rows) == counts["source_traces"] else round(
        len(rows) / max(counts["source_traces"], 1), 4
    )
    counts["source_error_spans"] = con.sql(
        "select count(*) from src_spans where status='ERROR'"
    ).fetchall()[0][0]
    counts["joined_error_spans"] = con.sql(
        "select count(*) from spans where status='ERROR'"
    ).fetchall()[0][0]
    counts["error_span_parity"] = (
        "EXACT"
        if counts["source_error_spans"] == counts["joined_error_spans"]
        else "MISMATCH"
    )

    results = summarize(rows)
    results["repeated_tool_calls"] = {
        "skipped": "tool_name/args_hash are structurally absent from this chat-only corpus"
    }

    by_benchmark = {}
    for benchmark in sorted({row["benchmark"] for row in rows}):
        part = [row for row in rows if row["benchmark"] == benchmark]
        by_benchmark[benchmark] = summarize(part)
        by_benchmark[benchmark]["repeated_tool_calls"] = results["repeated_tool_calls"]

    error_type_rows = fetch_dicts(
        con.sql(
            """
            select run_id, error_type, count(*) as n
            from spans
            where error_type is not null
            group by run_id, error_type
            """
        )
    )
    types = sorted({row["error_type"] for row in error_type_rows})
    error_type_results = {}
    error_type_by_benchmark = {}
    for error_type in types:
        affected = {
            row["run_id"] for row in error_type_rows if row["error_type"] == error_type
        }
        marked = []
        for row in rows:
            copy = dict(row)
            copy["error_type_present"] = int(row["run_id"] in affected)
            marked.append(copy)
        error_type_results[error_type] = rate_rows(marked, "error_type_present")
        error_type_by_benchmark[error_type] = {}
        for benchmark in sorted({row["benchmark"] for row in rows}):
            part = [row for row in marked if row["benchmark"] == benchmark]
            error_type_by_benchmark[error_type][benchmark] = rate_rows(
                part, "error_type_present"
            )

    report = {
        "dataset": "Exgentic/agent-llm-traces-v2",
        "method": {
            "store": str(STORE),
            "access": "direct read-only parquet checkpoint scan",
            "join": "source parquet trace_id -> session metadata; no attrs/properties scan",
            "memory_controls": "duckdb threads=1, memory_limit=2GB; small columns only",
        },
        "counts": counts,
        "timings": timings,
        "results": results,
        "by_benchmark": by_benchmark,
        "error_type_results": error_type_results,
        "error_type_by_benchmark": error_type_by_benchmark,
        "caveats": [
            "immediate_retries is same-name adjacency in a chat-only corpus, not proof of retry behavior",
            "same-name adjacency is constant in several benchmarks and otherwise confounded by run length/early termination",
            "error_adjacent_tools is error-adjacent spans; the corpus has no structured tool spans",
            "seven source sessions carry two trace ids each, so graph-run counts are 10063 while source sessions are 10056",
            "correlation is not causation; benchmark mix is a confounder",
        ],
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, sort_keys=True))
    print(json.dumps(report, indent=1))
    print(f"report -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
