"""R-011/R-013: concurrency claim names its arms; compatibility limit stated."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def readme():
    return (ROOT / "README.md").read_text(encoding="utf-8")


def test_150_claim_names_plain_and_budget20_arms_only():
    text = readme()
    assert "150 of 150" in text
    # the claim must name the arms it covers
    idx = text.index("150 of 150")
    window = text[max(0, idx - 400):idx + 400].lower()
    assert "plain arm" in window
    assert "budget-20" in window or "budget 20" in window
    # and must not claim all arms
    assert "all arms" not in window


def test_budget5_exhaustion_reported():
    text = readme().lower()
    assert "budget-5" in text or "budget 5" in text
    assert "exhausted" in text
    data = json.loads((ROOT / "results" / "concurrency.json").read_text())
    exhausted = data["arms"]["hot_budget_5"]["exhausted"]
    assert str(exhausted) in readme(), (
        f"budget-5 exhausted count {exhausted} not in README"
    )


def test_compatibility_limit_stated():
    """IM1 NOTE (improvements branch): R-101 changed what is tested. The MVP
    pinned the phrase "real-trace compatibility is untested"; that limitation
    no longer holds (SDK-generated OTLP verified). The test now pins the
    replacement honesty contract: scope must state what IS validated and
    what is not - it must never quietly drop the residual limitation."""
    text = readme().lower()
    assert "fixture contract" in text
    assert "no third-party producer validated" in text
    assert "sdk-generated" in text


def test_readme_figures_match_concurrency_json():
    text = readme()
    data = json.loads((ROOT / "results" / "concurrency.json").read_text())
    plain = data["arms"]["plain"]
    hot20 = data["arms"]["hot_budget_20"]
    assert plain["acknowledged"] == 150 and hot20["acknowledged"] == 150
    # retried counts named in the README where the arms are discussed
    assert str(hot20["retried"]) in text, "budget-20 retried count not in README"
    # vendored decisions copy matches the stage-owned snapshot byte for byte
    vendored = (ROOT / "operator_decisions.md").read_bytes()
    stage = Path(
        "/home/pauli/wspace/devpost/neo4j/.kiro/contest/relatetrace/3_implementation/plan/operator_decisions.md"
    ).read_bytes()
    assert vendored == stage, "vendored operator_decisions.md differs from the stage snapshot"
