"""T-006/T-032: setup, demo, telemetry, AI-use, third-party, limitations."""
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


def test_setup_and_demo_sections():
    text = readme()
    setup = section(text, "Setup")
    assert "pip install" in setup
    assert "install_relate" in setup
    demo = section(text, "Demo")
    assert "scripts/demo.sh" in demo


def test_telemetry_do_not_track():
    text = readme()
    assert "DO_NOT_TRACK=1" in text
    telemetry = section(text, "Telemetry")
    assert "DO_NOT_TRACK" in telemetry
    assert re.search(r"set[^.]*before[^.]*demo|before[^.]*demo", telemetry, re.IGNORECASE), (
        "telemetry section must say to set DO_NOT_TRACK=1 before the demo"
    )


def test_ai_tool_use_section():
    ai = section(readme(), "AI tool use")
    assert len(ai.strip()) > 100, "AI tool use section is empty"
    lowered = ai.lower()
    assert "devin" in lowered or "assistant" in lowered
    # no claim of a live model call in the product
    assert "no live model call" in lowered or "does not call" in lowered or "never calls" in lowered


def test_third_party_tools_complete():
    tools = section(readme(), "Third-party tools")
    for name in ("Relate", "relate-db", "neo4j", "pytest", "ruff", "PyYAML",
                 "jsonschema", "openapi-spec-validator", "SQLite"):
        assert name in tools, f"{name} missing from third-party tools"


def test_limitations_with_sources():
    text = readme()
    limitations = section(text, "Limitations")
    lowered = limitations.lower()
    assert "synthetic" in lowered and "fixture" in lowered, "synthetic fixture limit"
    assert "compatibility.md" in limitations, "link to compatibility doc"
    assert "untested" in lowered, "untested compatibility/RAM"
    assert "install" in lowered and ("network" in lowered or "prerequisite" in lowered), (
        "install prerequisite"
    )
    assert "demo harness" in lowered or "harness" in lowered, "demo-only enforcement"
    assert "linux" in lowered or "x86_64" in lowered, "platform scope"
    # precision caveat: started_ms millisecond precision
    assert "millisecond" in lowered or "precision" in lowered, "precision caveat"
