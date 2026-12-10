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


def step_ingest(fixture):
    from .ingest import ingest_file
    from .store import driver

    bolt_driver = driver()
    try:
        return ingest_file(fixture, bolt_driver)
    finally:
        bolt_driver.close()


def run_demo():
    fixture = os.environ.get("RELATE_FIXTURE", "fixtures/synthetic_runs.otlp.json")
    serve_process = None
    results = {}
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
