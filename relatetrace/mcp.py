"""Minimal JSON-RPC 2.0 client for Relate's MCP HTTP endpoint."""
from __future__ import annotations

import base64
import json
import urllib.request


def call_tool(url, auth, name, arguments, timeout_s=2.0):
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    token = base64.b64encode(auth.encode()).decode()
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Basic {token}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return json.loads(response.read().decode())


def read_cypher(url, auth, statement, parameters=None, timeout_s=2.0):
    envelope = call_tool(
        url,
        auth,
        "read_cypher",
        {
            "statement": statement,
            "parameters": parameters or {},
            "timeout_seconds": timeout_s,
        },
        timeout_s=timeout_s,
    )
    if "error" in envelope:
        raise RuntimeError(str(envelope["error"]))
    result = envelope.get("result", {})
    if result.get("isError"):
        raise RuntimeError(result.get("content", [{}])[0].get("text", "read_cypher error"))
    text = result.get("content", [{}])[0].get("text", "{}")
    return json.loads(text)
