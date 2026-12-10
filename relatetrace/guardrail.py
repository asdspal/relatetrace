"""Fail-closed guardrail check (D-017, D-024, D-027)."""
from __future__ import annotations

import json
import time

from .mcp import call_tool

GUARDRAIL_STATEMENT = (
    "MATCH (s:Span {run_id: $run, tool_name: $tool, args_hash: $ah, status: 'ERROR'}) "
    "RETURN count(s) AS prior_failures, collect(s.error_type)[0] AS error_type, "
    "collect(s.span_id)[0] AS failed_span_id LIMIT 10"
)

STATUSES = ("allowed", "blocked", "guardrail_unavailable")

DEADLINE_S = 2.0


def check(run_id, tool_name, args_hash, *, mcp_url, auth, invoke, deadline_s=DEADLINE_S):
    """Count prior failures; invoke the tool only when the answer is zero.

    Fail closed: any error, refusal, or timeout yields guardrail_unavailable
    and the tool is never invoked.
    """
    start = time.monotonic()
    try:
        remaining = deadline_s - (time.monotonic() - start)
        if remaining <= 0:
            raise TimeoutError("guardrail deadline exhausted before the call")
        envelope = call_tool(
            mcp_url,
            auth,
            "read_cypher",
            {
                "statement": GUARDRAIL_STATEMENT,
                "parameters": {"run": run_id, "tool": tool_name, "ah": args_hash},
                "timeout_seconds": 2,
            },
            timeout_s=max(remaining, 0.001),
        )
        if "error" in envelope:
            raise RuntimeError(str(envelope["error"]))
        result = envelope.get("result", {})
        if result.get("isError"):
            raise RuntimeError(result.get("content", [{}])[0].get("text", "read_cypher refused"))
        text = result.get("content", [{}])[0].get("text", "{}")
        data = json.loads(text)
        rows = data.get("rows", [])
        row = rows[0] if rows else {"prior_failures": 0, "error_type": None, "failed_span_id": None}
    except Exception as exc:  # noqa: BLE001 - fail closed on any error
        return {
            "status": "guardrail_unavailable",
            "prior_failures": None,
            "error": str(exc)[:300],
            "invocations": 0,
        }
    prior = int(row.get("prior_failures") or 0)
    if prior > 0:
        return {
            "status": "blocked",
            "prior_failures": prior,
            "error_type": row.get("error_type"),
            "failed_span_id": row.get("failed_span_id"),
            "invocations": 0,
        }
    invoke()
    return {
        "status": "allowed",
        "prior_failures": 0,
        "error_type": row.get("error_type"),
        "invocations": 1,
    }
