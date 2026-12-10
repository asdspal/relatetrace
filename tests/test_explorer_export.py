"""IM2: explorer export contract - deterministic, offline, count-honest."""
import json
import re

import pytest

relate = pytest.importorskip("relate")

from relatetrace.exporter import build_export, render_html

STORE = "store/relatetrace"


def _export():
    connection = relate.connect(STORE, read_only=True)
    try:
        return build_export(connection)
    finally:
        connection.close()


def test_export_is_byte_identical_across_runs():
    first = render_html(_export()).encode()
    second = render_html(_export()).encode()
    assert first == second


def test_export_has_no_network_references():
    html = render_html(_export())
    assert not re.findall(r"https?://[^\s\"<>]+", html)


def test_export_counts_match_store():
    export = _export()
    connection = relate.connect(STORE, read_only=True)
    try:
        span_count = connection.execute("MATCH (s:Span) RETURN count(*) AS n").fetchall()[0]["n"]
        run_count = connection.execute("MATCH (r:Run) RETURN count(*) AS n").fetchall()[0]["n"]
    finally:
        connection.close()
    assert export["counts"]["spans"] == span_count
    assert export["counts"]["runs"] == run_count


def test_export_positions_cover_every_span():
    export = _export()
    for span in export["spans"]:
        key = f"{span['run_id']}/{span['span_id']}"
        assert key in export["positions"], key


def test_export_format_version_and_payload_embedding():
    export = _export()
    assert export["format"] == "rtexplorer/v1"
    html = render_html(export)
    assert "</script" not in html.split('id="rt-data"')[1].split("</script>")[0]
    match = re.search(r'id="rt-data">(.*?)</script>', html, re.DOTALL)
    payload = json.loads(match.group(1).replace("<\\/", "</"))
    assert payload["format"] == "rtexplorer/v1"
    assert len(payload["spans"]) == export["counts"]["spans"]


def test_findings_reference_existing_spans_or_runs():
    export = _export()
    assert export["findings"], "demo store carries findings"
    run_ids = {r["run_id"] for r in export["runs"]}
    span_ids = {s["span_id"] for s in export["spans"]}
    for finding in export["findings"]:
        assert finding["run"] in run_ids
        for span_id in finding.get("spans") or []:
            assert span_id in span_ids, span_id
