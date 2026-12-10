"""Fail-closed: a missing answer never allows the tool call."""
from __future__ import annotations

import time

import pytest
from conftest import DeadListener

from relatetrace.guardrail import STATUSES, check

TIMING_LIMIT_S = 2.5  # 2-second deadline plus 500 ms scheduler margin (test constant)


def test_nonresponsive_endpoint_yields_unavailable_within_deadline():
    listener = DeadListener()
    invocations = []
    try:
        start = time.monotonic()
        outcome = check(
            "run-m1-pos",
            "run_tests",
            "a1b2c3d4e5f60718",
            mcp_url=f"http://127.0.0.1:{listener.port}/mcp",
            auth="relatetrace:test-local-credential",
            invoke=lambda: invocations.append(1),
        )
        elapsed = time.monotonic() - start
    finally:
        listener.stop()
    print(f"non-responsive elapsed {elapsed:.2f}s")
    assert outcome["status"] == "guardrail_unavailable"
    assert elapsed < TIMING_LIMIT_S
    assert invocations == []


def test_refused_connection_yields_unavailable():
    invocations = []
    outcome = check(
        "run-m1-pos",
        "run_tests",
        "a1b2c3d4e5f60718",
        mcp_url="http://127.0.0.1:1/mcp",
        auth="relatetrace:test-local-credential",
        invoke=lambda: invocations.append(1),
    )
    assert outcome["status"] == "guardrail_unavailable"
    assert invocations == []


def test_statuses_are_exactly_three():
    assert sorted(STATUSES) == ["allowed", "blocked", "guardrail_unavailable"]


def test_unavailable_reports_error_text():
    outcome = check(
        "run-m1-pos",
        "run_tests",
        "a1b2c3d4e5f60718",
        mcp_url="http://127.0.0.1:1/mcp",
        auth="relatetrace:test-local-credential",
        invoke=lambda: None,
    )
    assert outcome.get("error")
