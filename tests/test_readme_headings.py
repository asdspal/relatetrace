"""T-008: README section headings in exact order; secret files ignored."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HEADINGS = [
    "## Relate mode and reason",
    "## Graph model",
    "## Setup",
    "## Demo",
    "## Store",
    "## AI tool use",
    "## Third-party tools",
    "## Limitations",
    "## Telemetry",
]


def test_nine_level2_headings_in_order():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    lines = [line.rstrip() for line in text.splitlines() if line.startswith("## ")]
    assert lines == HEADINGS, f"headings differ: {lines}"


def test_secret_files_ignored():
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore
    assert "*.auth-token" in gitignore
