"""R-025 sub-case d: bounded memory exhaustion outcome, recorded not asserted."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = Path(os.environ.get("RELATETRACE_RESULTS_DIR", ROOT / "results"))
RUNBOOK = ROOT / "docs" / "runbook.md"

AS_BYTES = int(os.environ.get("RELATE_EXHAUST_AS_BYTES", "2147483648"))
TIMEOUT_S = int(os.environ.get("RELATE_EXHAUST_TIMEOUT_S", "300"))
HOST_FLOOR_KB = int(os.environ.get("RELATE_EXHAUST_HOST_FLOOR_KB", "4194304"))
OUTCOMES = {"write_refused", "serve_terminated", "completed", "timeout"}


def mem_available_kb():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1])
    raise AssertionError("MemAvailable missing from /proc/meminfo")


def test_runbook_entries_exist():
    text = RUNBOOK.read_text(encoding="utf-8")
    lowered = text.lower()
    assert "write refus" in lowered, "runbook lacks the write-refusal entry"
    assert "abnormal termination" in lowered or "terminated" in lowered, (
        "runbook lacks the abnormal-termination entry"
    )


def free_port():
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def test_bounded_exhaustion_outcome(tmp_path):
    floor_before = mem_available_kb()
    assert floor_before >= HOST_FLOOR_KB, (
        f"host MemAvailable {floor_before} kB below floor {HOST_FLOOR_KB} kB before run"
    )
    relate_bin = os.environ.get("RELATE_BIN") or shutil.which("relate")
    assert relate_bin, "relate binary missing"
    store = tmp_path / "store"
    seed = subprocess.run(
        [relate_bin, "--database", str(store), "--json", "CREATE (m:ProbeMarker {k: 'v'})"],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert seed.returncode == 0, seed.stdout + seed.stderr

    bolt_port = free_port()
    mcp_port = free_port()
    auth = "exhaust:test-credential"
    command = [
        "prlimit", f"--as={AS_BYTES}", "--",
        relate_bin, "serve", "--database", str(store),
        "--bolt", str(bolt_port), "--mcp", str(mcp_port), "--auth", auth,
    ]
    print("bounded serve command:", " ".join(command))
    serve = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )

    outcome = None
    detail = ""
    started = time.monotonic()

    def port_open(port):
        import socket

        sock = socket.socket()
        try:
            return sock.connect_ex(("127.0.0.1", port)) == 0
        finally:
            sock.close()

    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not port_open(mcp_port):
        if serve.poll() is not None:
            break
        time.sleep(0.05)

    try:
        if serve.poll() is not None:
            outcome = "serve_terminated"
            detail = "serve exited before opening the MCP port"
        else:
            # bounded ingest of the 16330-span generated store through bolt
            generated = tmp_path / "scale16330.json"
            subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "scale_store.py"),
                 "--spans", "16330", "--out", str(generated), "--run-prefix", "exhaust"],
                capture_output=True, text=True, timeout=300, check=True,
            )
            env = os.environ.copy()
            env["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{bolt_port}"
            env["RELATE_AUTH"] = auth
            ingest_code = (
                "import sys; from relatetrace.ingest import ingest_file; "
                "from relatetrace.store import driver; "
                "d = driver()\n"
                "try:\n"
                "    ingest_file(sys.argv[1], d); print('ingest completed')\n"
                "except Exception as exc:\n"
                "    print('ingest error:', type(exc).__name__, str(exc)[:300])\n"
                "finally:\n"
                "    d.close()\n"
            )
            try:
                ing = subprocess.run(
                    [sys.executable, "-c", ingest_code, str(generated)],
                    capture_output=True, text=True, env=env,
                    timeout=max(0, TIMEOUT_S - (time.monotonic() - started)),
                    check=False,
                )
                print("ingest stdout:", ing.stdout[-600:])
                print("ingest stderr:", ing.stderr[-300:])
                if serve.poll() is not None:
                    outcome = "serve_terminated"
                    detail = f"serve exited during ingest; ingest rc {ing.returncode}"
                elif "ingest completed" in ing.stdout:
                    outcome = "completed"
                    detail = "bounded ingest finished inside the address-space cap"
                else:
                    outcome = "write_refused"
                    detail = ing.stdout.strip().splitlines()[-1][:300] if ing.stdout.strip() else "ingest refused"
            except subprocess.TimeoutExpired:
                outcome = "timeout"
                detail = f"ingest did not finish within {TIMEOUT_S}s"
    finally:
        if serve.poll() is None:
            serve.terminate()
            try:
                serve.wait(timeout=5)
            except subprocess.TimeoutExpired:
                serve.kill()
                serve.wait(timeout=5)
        elapsed = round(time.monotonic() - started, 2)

    floor_after = mem_available_kb()
    assert floor_after >= HOST_FLOOR_KB, (
        f"host MemAvailable {floor_after} kB below floor {HOST_FLOOR_KB} kB after run"
    )
    assert outcome in OUTCOMES, f"unlabeled outcome: {outcome}"
    record = {
        "test": "T-025-d",
        "measurement_valid": True,
        "measured": outcome,
        "target": "engine response to memory exhaustion is UNTESTED; outcome recorded not asserted",
        "target_met": None,
        "decision_ref": None,
        "outcome": outcome,
        "detail": detail,
        "elapsed_s": elapsed,
        "as_bytes": AS_BYTES,
        "mem_available_before_kb": floor_before,
        "mem_available_after_kb": floor_after,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / "exhaustion.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"recorded outcome: {outcome} ({detail}) in {elapsed}s")
