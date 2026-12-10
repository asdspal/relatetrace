"""T-034: graph model table matches the query text; mode and reason named."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def section(text, heading):
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    assert match, f"section {heading} missing"
    return match.group(1)


def test_graph_model_table_rows_and_columns():
    graph = section(readme(), "Graph model")
    assert "Relationships traversed" in graph
    for motif in ("M1", "M2", "M3", "M4", "guardrail"):
        rows = [line for line in graph.splitlines() if line.strip().startswith("|") and motif in line]
        assert rows, f"no table row for {motif}"
    assert "not traversed" in graph
    # M1/M2/guardrail use Span properties only
    for motif in ("M1", "M2", "guardrail"):
        row = next(line for line in graph.splitlines() if line.strip().startswith(f"| {motif}"))
        assert "not traversed" in row, f"{motif} row must say not traversed: {row}"
    # M3 traverses DERIVED_FROM; M4 traverses CARRIES_CONSTRAINT
    m3 = next(line for line in graph.splitlines() if line.strip().startswith("| M3"))
    assert "DERIVED_FROM" in m3
    m4 = next(line for line in graph.splitlines() if line.strip().startswith("| M4"))
    assert "CARRIES_CONSTRAINT" in m4
    # stored but unused edges named as not traversed
    for edge in ("CHILD_OF", "FOLLOWED_BY", "READ_BLOB", "WROTE_BLOB"):
        assert edge in graph, f"{edge} not mentioned in graph model section"


def test_mode_and_reason_section():
    mode = section(readme(), "Relate mode and reason")
    assert "directory store" in mode.lower()
    assert "D-002" in mode
    assert "D-003" in mode
    assert "read-only" in mode.lower()
    assert "serve" in mode.lower()
