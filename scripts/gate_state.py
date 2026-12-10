#!/usr/bin/env python3
"""Classify one measurement outcome file (milestones.md section 4).

Prints `<test> <STATE> <measured> <decision_ref>` and exits 0 for PASS or
NARROWED, 1 for FAIL.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

NARROWING_ROWS = ("T-025-p95", "T-025-d", "T-036")
DECISION_ROWS = ("T-024-safe", "T-027")


def classify(outcome, decisions_text):
    """Apply the five rules in order; return (state, exit_code)."""
    if not isinstance(outcome, dict) or not outcome.get("measurement_valid"):
        return "FAIL", 1
    test = outcome.get("test", "")
    if outcome.get("target_met") is True:
        return "PASS", 0
    if test in NARROWING_ROWS:
        return "NARROWED", 0
    if test in DECISION_ROWS and outcome.get("target_met") is False:
        ref = outcome.get("decision_ref")
        if ref and ref in decisions_text:
            return "NARROWED", 0
    return "FAIL", 1


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("outcome")
    parser.add_argument("--decisions", default=None)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    decisions_path = Path(args.decisions) if args.decisions else root / "operator_decisions.md"
    decisions_text = ""
    if decisions_path.exists():
        decisions_text = decisions_path.read_text(encoding="utf-8")
    try:
        with open(args.outcome, encoding="utf-8") as handle:
            outcome = json.load(handle)
    except (OSError, json.JSONDecodeError):
        outcome = None
    state, code = classify(outcome, decisions_text)
    test = outcome.get("test", "?") if isinstance(outcome, dict) else "?"
    measured = outcome.get("measured", "?") if isinstance(outcome, dict) else "?"
    ref = outcome.get("decision_ref") if isinstance(outcome, dict) else None
    print(f"{test} {state} {measured} {ref}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
