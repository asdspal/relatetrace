"""R-030/R-033: demo egress limited to loopback and unix sockets (verification)."""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LOOPBACK = re.compile(r"127\.0\.0\.1|127\.1\b")


def test_demo_under_strace_has_only_loopback_or_unix_destinations(tmp_path):
    trace_path = tmp_path / "trace.log"
    env = {
        "PATH": f"{Path.home()}/.local/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(Path.home()),
        "RELATETRACE_RESULTS_DIR": str(tmp_path / "res"),
    }
    result = subprocess.run(
        [
            "strace", "-f", "-o", str(trace_path),
            "-e", "trace=connect,sendto,sendmsg",
            "env", "-i", *sorted(f"{key}={value}" for key, value in env.items()),
            "bash", "scripts/demo.sh",
        ],
        capture_output=True, text=True, cwd=ROOT, timeout=300, check=False,
    )
    assert result.returncode == 0, (
        f"demo under env -i failed: {result.stdout[-400:]}{result.stderr[-400:]}"
    )
    trace = trace_path.read_text(errors="replace")
    destinations = []
    for line in trace.splitlines():
        for match in re.finditer(r"inet_addr\(\"([^\"]+)\"\)", line):
            destinations.append(("inet", match.group(1)))
        for match in re.finditer(r"sin_addr=inet_addr\(\"([^\"]+)\"\)", line):
            destinations.append(("sin", match.group(1)))
        for match in re.finditer(r'sun_path="([^"]+)"', line):
            destinations.append(("unix", match.group(1)))
    non_loopback = [
        destination
        for kind, destination in destinations
        if kind in ("inet", "sin") and not destination.startswith("127.")
    ]
    print(f"total destinations: {len(destinations)}; non-loopback inet: {non_loopback}")
    assert not non_loopback, f"non-loopback egress destinations: {non_loopback}"
    # key-like variables absent in the demo's environment
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        assert key not in env


def test_demo_under_env_i_exits_zero_without_keys(tmp_path):
    env = {
        "PATH": f"{Path.home()}/.local/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(Path.home()),
        "RELATETRACE_RESULTS_DIR": str(tmp_path / "res2"),
    }
    result = subprocess.run(
        ["env", "-i", *sorted(f"{key}={value}" for key, value in env.items()),
         "bash", "scripts/demo.sh"],
        capture_output=True, text=True, cwd=ROOT, timeout=300, check=False,
    )
    assert result.returncode == 0, (
        f"demo failed with env -i: {result.stdout[-300:]}{result.stderr[-300:]}"
    )
