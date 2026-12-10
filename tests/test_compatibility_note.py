import re
from pathlib import Path

import pytest

NOTE = Path(__file__).resolve().parents[1] / "docs" / "compatibility.md"


@pytest.fixture(scope="module")
def text():
    return NOTE.read_text(encoding="utf-8")


def test_note_exists_and_has_required_phrases(text):
    assert "fixture contract" in text
    assert "real-trace compatibility is untested" in text
    assert "OD-004" in text


def test_note_names_fixture_as_synthetic(text):
    assert "synthetic" in text.lower()


def test_note_does_not_claim_producer_compatibility(text):
    assert not re.search(r"compatible with\s+[A-Z][A-Za-z]+", text), (
        "note claims compatibility with a named producer"
    )
