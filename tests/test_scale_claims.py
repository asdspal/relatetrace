"""R-025: docs/scale.md claims match the committed measurement files only."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# reads only committed results, never RELATETRACE_RESULTS_DIR (OD-016 item 1)
RESULTS = ROOT / "results"
SCALE_MD = ROOT / "docs" / "scale.md"


def doc_text():
    return SCALE_MD.read_text(encoding="utf-8")


def test_scale_doc_exists_with_required_statements():
    text = doc_text()
    assert "16330" in text, "largest measured store not named"
    assert "results/scale.json" in text
    assert "results/scale_p95.json" in text
    assert "results/exhaustion.json" in text
    assert "results/guardrail_latency.json" in text
    lowered = text.lower()
    assert "untested" in lowered
    assert "163300" in text, "the unmeasured 100x size must be listed as untested"
    assert re.search(r"163300[^\n]*untested|untested[^\n]*163300", lowered), (
        "163300 must be marked untested"
    )
    assert "unindexed" in lowered, "unindexed access path decision (OD-005) not recorded"


def test_scale_doc_figures_match_results():
    text = doc_text()
    scale = json.loads((RESULTS / "scale.json").read_text())
    largest = scale["sizes"]["16330"]
    assert str(largest["guardrail_p95_ms"]) in text, (
        f"p95 {largest['guardrail_p95_ms']} not in scale.md"
    )
    assert str(largest["serve_rss_kb"]) in text, (
        f"RSS {largest['serve_rss_kb']} not in scale.md"
    )
    assert "NodeIndexSeek" in text, "guardrail PROFILE operator not named"
    p95 = json.loads((RESULTS / "scale_p95.json").read_text())
    assert str(p95["target_met"]).lower() in text.lower() or "pass" in text.lower()
    exhaustion = json.loads((RESULTS / "exhaustion.json").read_text())
    assert exhaustion["outcome"] in text, (
        f"exhaustion outcome {exhaustion['outcome']} not in scale.md"
    )
    fixture = json.loads((RESULTS / "guardrail_latency.json").read_text())
    assert str(fixture["p95_ms"]) in text, (
        f"22-span fixture p95 {fixture['p95_ms']} not in scale.md"
    )


def test_no_unmeasured_size_claimed():
    text = doc_text()
    lowered = text.lower()
    # sizes other than 1633/16330 must not appear as measured claims
    for size in ("163300", "100x"):
        for line in lowered.splitlines():
            if size in line:
                assert "untested" in line or "not measured" in line or "outside" in line, (
                    f"{size} appears outside an untested/narrowed context: {line}"
                )
