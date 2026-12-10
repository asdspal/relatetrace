"""Canonical Cypher statements used by RelateTrace."""

WINDOW_QUERY = """
MATCH (a:Span {run_id: $run, kind: 'tool'}), (b:Span {run_id: $run, kind: 'tool'})
WHERE a.tool_name = b.tool_name AND a.args_hash = b.args_hash
  AND (b.started_ms > a.started_ms OR (b.started_ms = a.started_ms AND b.span_id >= a.span_id))
  AND b.started_ms - a.started_ms <= $window_ms
WITH a, collect(b.span_id) AS win, count(b) AS n
WHERE n >= $repeats
RETURN a.span_id AS anchor, win AS window, n"""
