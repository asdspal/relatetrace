"""Failure-signature analysis: structural features vs. ground-truth outcomes.

This is the utility centerpiece: questions a single-trace viewer CANNOT ask,
answered across 10k real runs in set-based graph queries. Honest contract:
report negative and null results alongside positive ones; correlation is
not causation and the report says so.
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import os

from conftest import launch_relate

from relatetrace.store import driver

# Structural features per run, computed in set-based Cypher (not per-run loops).
FEATURE_QUERIES = {
    # spans with ERROR status per run
    "error_spans": (
        "MATCH (s:Span) WHERE s.status = 'ERROR' "
        "RETURN s.run_id AS run_id, count(*) AS value"
    ),
    # repeated identical tool calls: same tool+args_hash 3+ times in a run
    "repeated_tool_calls": (
        "MATCH (s:Span) WHERE s.tool_name IS NOT NULL AND s.args_hash IS NOT NULL "
        "WITH s.run_id AS run_id, s.tool_name AS tool, s.args_hash AS args, count(*) AS n "
        "WHERE n >= 3 "
        "RETURN run_id, count(*) AS value"
    ),
    # immediate retry: consecutive spans in the chain share the same op/name
    "immediate_retries": (
        "MATCH (a:Span)-[:FOLLOWED_BY]->(b:Span) "
        "WHERE a.name = b.name AND a.name IS NOT NULL "
        "RETURN a.run_id AS run_id, count(*) AS value"
    ),
    # spans immediately preceding an error span (error adjacency)
    "error_adjacent_tools": (
        "MATCH (a:Span)-[:FOLLOWED_BY]->(e:Span) WHERE e.status = 'ERROR' "
        "RETURN a.run_id AS run_id, count(*) AS value"
    ),
    # run size
    "span_count": (
        "MATCH (s:Span) RETURN s.run_id AS run_id, count(*) AS value"
    ),
    # chain depth proxy: longest FOLLOWED_BY chain length per run (edge count)
    "chain_edges": (
        "MATCH (a:Span)-[r:FOLLOWED_BY]->(b:Span) "
        "RETURN a.run_id AS run_id, count(r) AS value"
    ),
    # hierarchy presence: does the run have CHILD_OF structure at all
    "hierarchy_edges": (
        "MATCH (a:Span)-[r:CHILD_OF]->(b:Span) "
        "RETURN a.run_id AS run_id, count(r) AS value"
    ),
}



def launch_big_store(store):
    """launch_relate seeds a marker write with a 10s timeout - fine for
    scratch stores, fatal for multi-GB ones that open slowly. For an
    already-built bulk store there is nothing to seed: start serve and
    wait patiently for the port."""
    import socket
    import subprocess

    def free_port():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    def port_open(port):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            return False

    from conftest import RelateServer
    bolt_port, mcp_port = free_port(), free_port()
    auth = "relatetrace:test-local-credential"
    env = os.environ.copy()
    env.update({
        "RELATE_DATABASE": str(store),
        "RELATE_BOLT_PORT": str(bolt_port),
        "RELATE_MCP_PORT": str(mcp_port),
        "RELATE_AUTH": auth,
    })
    root = Path(__file__).resolve().parents[2]
    process = subprocess.Popen(
        ["bash", str(root / "scripts" / "serve.sh")],
        cwd=root, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline and not port_open(mcp_port):
        if process.poll() is not None:
            out_text, err = process.communicate()
            raise RuntimeError(f"serve exited {process.returncode}: {out_text}{err}")
        time.sleep(1)
    if not port_open(mcp_port):
        process.kill()
        raise RuntimeError("serve did not open MCP port within 600s")
    return RelateServer(process, store, bolt_port, mcp_port, auth)


def main():
    labels = pd.read_csv("tests/fixtures/real_world/exgentic_labels.csv")
    # run_key in labels is the exgentic run_id, but the graph keys on trace_id.
    # The adapter maps traceId -> run_id, so join on the span's trace id:
    # labels carry session/run ids; we need the trace link. The exgentic
    # rows embedded trace_id inside spans; the labels csv has run_key from
    # the row. We join through the store: most runs' run_id IS the trace id.
    store = Path("/home/pauli/rt-large-store")
    server = launch_big_store(store)
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{server.bolt_port}"
    os.environ["RELATE_AUTH"] = server.auth
    bolt = driver()
    out = {}
    try:
        # large stores take time to open; probe with patient retries instead
        # of dying on the first handshake timeout
        deadline = time.monotonic() + 300
        while True:
            try:
                with bolt.session() as s:
                    s.run("RETURN 1 AS ok").consume()
                break
            except Exception:  # noqa: BLE001
                if time.monotonic() > deadline:
                    raise
                time.sleep(3)
        frames = {}
        for name, query in FEATURE_QUERIES.items():
            t0 = time.monotonic()
            with bolt.session() as s:
                rows = s.run(query).values()
            frames[name] = pd.DataFrame(rows, columns=["run_id", name]).set_index("run_id")
            out[f"query_seconds_{name}"] = round(time.monotonic() - t0, 2)
        feats = pd.concat(frames.values(), axis=1).fillna(0)
        feats.index.name = "run_id"
        feats = feats.reset_index()
        out["runs_with_features"] = len(feats)

        # join path: exgentic session_id is "<run_id>_<conversation.id>" and
        # spans carry gen_ai.conversation.id in attrs. Extract per-run
        # conversation ids from one span each, invert to run_key.
        with bolt.session() as s:
            rows = s.run(
                "MATCH (sp:Span) WITH sp.run_id AS run_id, sp.attrs AS attrs "
                "RETURN run_id, attrs ORDER BY run_id"
            ).values()
        conv_by_run = {}
        seen = set()
        for run_id, attrs in rows:
            if run_id in seen:
                continue
            seen.add(run_id)
            try:
                conv_by_run[run_id] = json.loads(attrs or "{}").get("gen_ai.conversation.id")
            except json.JSONDecodeError:
                conv_by_run[run_id] = None
        out["runs_missing_conversation_id"] = sum(1 for v in conv_by_run.values() if not v)
        # invert: conversation id -> session suffix -> label run_key
        labels["conv_id"] = labels["session_id"].astype(str).str.rsplit("_", n=1).str[-1]
        conv_to_key = dict(zip(labels["conv_id"], labels["run_key"]))
        feats["run_key"] = feats["run_id"].map(lambda rid: conv_to_key.get(conv_by_run.get(rid) or ""))
        merged = feats.merge(labels, on="run_key", how="left", suffixes=("", "_y"))
        join_rate = merged["success"].notna().mean()
        out["label_join_rate"] = round(float(join_rate), 4)

        if join_rate < 0.5:
            # fall back: labels keyed differently - report honestly, stop.
            out["error"] = ("label join rate too low - run_key is not trace_id; "
                            "labels sidecar must carry the trace id")
            Path("results/validation/failure_signatures.json").write_text(json.dumps(out, indent=1))
            print(json.dumps(out, indent=1))
            return 1

        results = {}
        n_fail = (~merged["success"]).sum()
        n_total = len(merged)
        base_rate = n_fail / n_total
        results["baseline_failure_rate"] = round(float(base_rate), 4)
        results["n_runs"] = int(n_total)
        results["n_failed"] = int(n_fail)
        for feature in ("error_spans", "repeated_tool_calls", "immediate_retries",
                        "error_adjacent_tools"):
            has = merged[feature] > 0
            n_with = int(has.sum())
            if n_with < 30:
                results[feature] = {"skipped": f"only {n_with} runs have it - too few"}
                continue
            rate_with = float((~merged.loc[has, "success"]).mean())
            rate_without = float((~merged.loc[~has, "success"]).mean())
            results[feature] = {
                "runs_with": n_with,
                "failure_rate_with": round(rate_with, 4),
                "failure_rate_without": round(rate_without, 4),
                "rate_ratio": round(rate_with / max(rate_without, 1e-9), 2),
            }
        # size/depth distributions for failed vs successful
        for feature in ("span_count", "chain_edges", "hierarchy_edges"):
            if feature in merged:
                results[f"{feature}_failed_mean"] = round(float(merged.loc[~merged["success"], feature].mean()), 2)
                results[f"{feature}_success_mean"] = round(float(merged.loc[merged["success"], feature].mean()), 2)
        out["results"] = results
    finally:
        bolt.close()
        server.stop()
    path = Path("results/validation/failure_signatures.json")
    path.write_text(json.dumps(out, indent=2, sort_keys=True))
    print(json.dumps(out, indent=1))
    print(f"report -> {path}")


if __name__ == "__main__":
    sys.exit(main())
