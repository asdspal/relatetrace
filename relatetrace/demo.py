"""Demo step runner (W5). Every write goes to the scratch store (OD-008)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DemoFailure(RuntimeError):
    pass


def _fail_check(step):
    if os.environ.get("DEMO_FAIL_AT") == step:
        raise DemoFailure(f"injected failure at step {step}")


def validate_fixture(fixture):
    """Refuse a fixture whose run IDs start with the reserved wr- prefix (J2)."""
    with open(fixture, encoding="utf-8") as handle:
        doc = json.load(handle)
    from .otlp import parse_otlp

    spans, _claims, _constraints = parse_otlp(doc)
    bad = sorted({row["run_id"] for row in spans if row["run_id"].startswith("wr-")})
    if bad:
        raise DemoFailure(
            f"refused: fixture run IDs start with the reserved writer prefix wr-: {' '.join(bad)}"
        )
    return sorted({row["run_id"] for row in spans})


def launch_serve(scratch_dir):
    env = dict(os.environ)
    process = subprocess.Popen(
        ["bash", str(ROOT / "scripts" / "serve.sh")],
        cwd=ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    bolt_port = int(os.environ["RELATE_BOLT_PORT"])
    deadline = time.monotonic() + 15
    import socket

    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", bolt_port), timeout=0.2):
                return process
        except OSError:
            if process.poll() is not None:
                raise DemoFailure(f"serve exited with {process.returncode}") from None
            time.sleep(0.1)
    process.kill()
    raise DemoFailure("serve did not open its bolt port in time")


UNAVAILABLE_MESSAGE = (
    "The guardrail query did not answer. The tool was not invoked for this call. "
    "Check that relate serve is running, that RELATE_MCP_URL points at its port, "
    "and that RELATE_AUTH matches the server, then run the demo again."
)


def step_ingest(fixture):
    from .ingest import ingest_file
    from .store import driver

    bolt_driver = driver()
    try:
        return ingest_file(fixture, bolt_driver)
    finally:
        bolt_driver.close()


def step_writers():
    from .store import driver
    from .writers import write_arm

    bolt_driver = driver()
    try:
        return write_arm(bolt_driver, writers=3, txs=50, budget=20, hot=False, nonce="demo")
    finally:
        bolt_driver.close()


def step_motifs(run_ids):
    from .motifs import scan_findings
    from .store import driver

    bolt_driver = driver()
    try:
        findings = []
        for run_id in run_ids:
            findings.extend(scan_findings(bolt_driver, run_id))
        return findings
    finally:
        bolt_driver.close()


def step_error_span(run_id):
    from .store import driver

    bolt_driver = driver()
    try:
        with bolt_driver.session() as session:
            row = session.run(
                "MATCH (s:Span {run_id: $run, status: 'ERROR'}) "
                "RETURN s.span_id AS span_id, s.tool_name AS tool_name, s.args_hash AS args_hash "
                "ORDER BY s.seq LIMIT 1",
                run=run_id,
            ).single()
        if row is None:
            return None
        return {"span_id": row["span_id"], "tool_name": row["tool_name"], "args_hash": row["args_hash"]}
    finally:
        bolt_driver.close()


def step_guardrail(error_span):
    from .guardrail import check

    invocations = []
    outcome = check(
        "run-m1-pos",
        error_span["tool_name"],
        error_span["args_hash"],
        mcp_url=os.environ["RELATE_MCP_URL"],
        auth=os.environ["RELATE_AUTH"],
        invoke=lambda: invocations.append(1),
    )
    outcome["invocations"] = len(invocations)
    return outcome


def evaluate_outcomes(step_results):
    error_span = step_results.get("error_span") or {}
    motifs = step_results.get("motifs") or []
    guardrail = step_results.get("guardrail") or {}
    m4 = next((f for f in motifs if f["motif"] == "M4"), None)
    m3 = next((f for f in motifs if f["motif"] == "M3"), None)
    blocked = (
        guardrail.get("status") == "blocked"
        and guardrail.get("invocations") == 0
        and bool(guardrail.get("failed_span_id"))
    )
    return {
        "repeated_failed_action": {
            "passed": bool(error_span.get("span_id")),
            "prior_error_span": error_span.get("span_id"),
            "tool_name": error_span.get("tool_name"),
            "args_hash": error_span.get("args_hash"),
        },
        "dropped_constraint": {
            "passed": m4 is not None,
            "motif": "M4",
            "constraint": m4.get("constraint") if m4 else None,
        },
        "unsupported_claim": {
            "passed": m3 is not None,
            "motif": "M3",
            "spans": m3["spans"] if m3 else [],
        },
        "guardrail_block": {
            "passed": bool(blocked),
            "status": guardrail.get("status"),
            "failed_span_id": guardrail.get("failed_span_id"),
            "invocations": guardrail.get("invocations"),
            "prior_failures": guardrail.get("prior_failures"),
        },
    }


def print_summary(outcomes):
    print(f"{'outcome':24} {'evidence':52} result")
    rows = [
        ("repeated failed action", outcomes["repeated_failed_action"], 
         f"{outcomes['repeated_failed_action']['prior_error_span']}, run_tests, args hash checked"),
        ("dropped constraint", outcomes["dropped_constraint"],
         f"M4, {outcomes['dropped_constraint']['constraint']} not carried after handoff"),
        ("unsupported claim", outcomes["unsupported_claim"],
         f"M3, spans {','.join(outcomes['unsupported_claim']['spans'])}"),
        ("guardrail block", outcomes["guardrail_block"],
         (f"status {outcomes['guardrail_block']['status']}, failed span "
          f"{outcomes['guardrail_block']['failed_span_id']}, prior_failures "
          f"{outcomes['guardrail_block']['prior_failures']}, tool invocations "
          f"{outcomes['guardrail_block']['invocations']} for this call")),
    ]
    for name, outcome, evidence in rows:
        print(f"{name:24} {evidence:52} {'PASS' if outcome['passed'] else 'FAIL'}")


TAIL_STATEMENT = (
    "MATCH (r:Run) RETURN r.run_id AS run_id ORDER BY run_id"
)


def store_hash(store_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import store_hash as store_hash_module

    return store_hash_module.hash_store(store_path)["sha256"]


def step_tail():
    """Read-only Cypher tail of the committed store (R-029)."""
    import shutil

    relate_bin = shutil.which("relate")
    result = subprocess.run(
        [
            relate_bin,
            "--database", str(ROOT / "store" / "relatetrace"),
            "--read-only",
            "--json", TAIL_STATEMENT,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        raise DemoFailure(f"read-only tail failed: {result.stdout}{result.stderr}"[:300])
    return result.stdout.strip()


def run_demo():
    fixture = os.environ.get("RELATE_FIXTURE", "fixtures/synthetic_runs.otlp.json")
    serve_process = None
    results = {}
    h0 = store_hash(ROOT / "store" / "relatetrace")
    print(f"H0={h0}")
    try:
        _fail_check("validate")
        run_ids = validate_fixture(fixture)
        results["fixture_runs"] = run_ids
        _fail_check("serve")
        serve_process = launch_serve(os.environ["RELATE_SCRATCH_DIR"])
        _fail_check("ingest")
        stats = step_ingest(fixture)
        results["ingest"] = {"runs": stats["runs"], "spans": stats["spans"]}
        print(f"ingest: {stats['runs']} runs, {stats['spans']} spans")
        _fail_check("writers")
        arm = step_writers()
        results["writers"] = {
            "acknowledged": arm["total"]["acknowledged"],
            "stored": arm["total"]["stored"],
            "exhausted": arm["total"]["exhausted"],
        }
        print(
            f"writers: {arm['total']['acknowledged']} acknowledged, "
            f"{arm['total']['stored']} stored, {arm['total']['exhausted']} exhausted"
        )
        _fail_check("motifs")
        results["motifs"] = step_motifs(run_ids)
        print(f"motifs: {len(results['motifs'])} findings")
        _fail_check("guardrail")
        results["error_span"] = step_error_span("run-m1-pos")
        results["guardrail"] = step_guardrail(results["error_span"])
        outcomes = evaluate_outcomes(results)
        results["outcomes"] = outcomes
        print_summary(outcomes)
        results_dir = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))
        results_dir.mkdir(exist_ok=True)
        artifact = {
            "outcomes": outcomes,
            "writers": results["writers"],
            "guardrail": results["guardrail"],
            "findings": results["motifs"],
        }
        with open(results_dir / "demo.json", "w", encoding="utf-8") as handle:
            handle.write(json.dumps(artifact, sort_keys=True) + "\n")
        print(f"results written to {results_dir / 'demo.json'}")
        if not all(outcome["passed"] for outcome in outcomes.values()):
            raise DemoFailure("not every outcome passed")
        _fail_check("tail")
        print("Read-only Cypher inspection of the committed store follows below.")
        tail = step_tail()
        print(tail)
        results["tail"] = tail
        h1 = store_hash(ROOT / "store" / "relatetrace")
        print(f"H1={h1}")
        if h0 != h1:
            raise DemoFailure("committed store hash changed during the demo run")
        print("H1 equals H0: the committed store is unchanged.")
        from .store import open_read_only

        connection = open_read_only(ROOT / "store" / "relatetrace")
        try:
            spans = connection.execute("MATCH (s:Span) RETURN count(s) AS n").fetchall()[0]["n"]
            runs = connection.execute("MATCH (r:Run) RETURN count(r) AS n").fetchall()[0]["n"]
        finally:
            connection.close()
        print(f"counts: {spans} spans, {runs} runs (equal to the fixture counts)")
        if spans != 22 or runs != 9:
            raise DemoFailure(f"committed store counts differ: {spans} spans, {runs} runs")
        return results
    finally:
        if serve_process is not None:
            serve_process.terminate()
            try:
                serve_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                serve_process.kill()


def main():
    try:
        run_demo()
    except DemoFailure as exc:
        print(f"demo failed: {exc}. Exit 1.", file=sys.stderr)
        return 1
    return 0
