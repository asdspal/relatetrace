"""S5 spike: does `relate serve --read-only` enforce the D-027 policy server-side?"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest
from conftest import free_port, port_open

ROOT = Path(__file__).resolve().parents[1]


def _seed_store(path):
    relate_bin = shutil.which("relate")
    seed = subprocess.run(
        [relate_bin, "--database", str(path), "--json", "CREATE (:Probe {x: 1})"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert seed.returncode == 0, seed.stdout + seed.stderr


def _serve(store, read_only):
    bolt_port = free_port()
    mcp_port = free_port()
    auth = "relatetrace:test-local-credential"
    cmd = [
        shutil.which("relate"),
        "serve",
        "--database", str(store),
        "--bolt", str(bolt_port),
        "--mcp", str(mcp_port),
        "--auth", auth,
        "--host", "127.0.0.1",
    ]
    if read_only:
        cmd.append("--read-only")
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not port_open(mcp_port):
        if process.poll() is not None:
            out, err = process.communicate()
            raise AssertionError(f"serve exited {process.returncode}: {out}{err}")
        time.sleep(0.05)
    return process, mcp_port, auth


def _rpc(mcp_port, auth, payload, timeout=3):
    token = base64.b64encode(auth.encode()).decode()
    request = urllib.request.Request(
        f"http://127.0.0.1:{mcp_port}/mcp",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Basic {token}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode())


def _tools(mcp_port, auth):
    reply = _rpc(mcp_port, auth, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    return [tool["name"] for tool in reply.get("result", {}).get("tools", [])]


def _call(mcp_port, auth, statement):
    return _rpc(mcp_port, auth, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "read_cypher", "arguments": {"statement": statement, "timeout_seconds": 2}},
    })


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    base = tmp_path_factory.mktemp("s5spike")
    writable_store = base / "writable"
    readonly_store = base / "readonly"
    _seed_store(writable_store)
    shutil.copytree(writable_store, readonly_store)
    return writable_store, readonly_store


@pytest.mark.xfail(strict=True, reason="red reference: a writable serve lists write_cypher")
def test_writable_reference_lists_write_cypher(stores):
    """Red reference: on a writable serve write_cypher IS listed (the assumption fails here)."""
    writable_store, _ = stores
    process, mcp_port, auth = _serve(writable_store, read_only=False)
    try:
        tools = _tools(mcp_port, auth)
        print(f"writable tools: {tools}")
        assert "write_cypher" not in tools, "writable serve lists write_cypher (expected red reference)"
    finally:
        process.terminate()
        process.wait(timeout=5)


def test_read_only_serve_hides_write_cypher(stores):
    _w, readonly_store = stores
    process, mcp_port, auth = _serve(readonly_store, read_only=True)
    try:
        tools = _tools(mcp_port, auth)
        print(f"read-only tools: {tools}")
        assert "write_cypher" not in tools
        reply = _call(mcp_port, auth, "RETURN 1 AS one")
        assert "1" in json.dumps(reply)
        refused = _call(mcp_port, auth, "CREATE (:Nope {x: 1})")
        assert refused.get("result", {}).get("isError") is True
    finally:
        process.terminate()
        process.wait(timeout=5)
