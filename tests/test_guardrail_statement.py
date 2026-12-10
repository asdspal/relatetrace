"""T-025 part a: the guardrail statement shape."""
from __future__ import annotations

from relatetrace.guardrail import GUARDRAIL_STATEMENT


def test_statement_ends_with_limit_10():
    assert GUARDRAIL_STATEMENT.strip().endswith("LIMIT 10")


def test_statement_projects_failed_span_id():
    assert "collect(s.span_id)[0] AS failed_span_id" in GUARDRAIL_STATEMENT


def test_statement_names_no_write_tools():
    assert "write_cypher" not in GUARDRAIL_STATEMENT
    assert "get_schema" not in GUARDRAIL_STATEMENT


def test_statement_is_run_bound():
    assert "run_id: $run" in GUARDRAIL_STATEMENT
    assert "tool_name: $tool" in GUARDRAIL_STATEMENT
    assert "args_hash: $ah" in GUARDRAIL_STATEMENT
