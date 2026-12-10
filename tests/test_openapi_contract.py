"""docs/openapi.yaml validates and pins timeout_seconds 2."""
from __future__ import annotations

from pathlib import Path

import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[1]


def _spec():
    path = ROOT / "docs" / "openapi.yaml"
    assert path.exists(), "docs/openapi.yaml does not exist"
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_openapi_validates():
    validate(_spec())


def test_timeout_seconds_required_and_fixed_at_2():
    spec = _spec()
    args = (
        spec["components"]["schemas"]["GuardrailToolCallRequest"]["properties"]["params"]["properties"]["arguments"]
    )
    assert "timeout_seconds" in args["required"]
    assert args["properties"]["timeout_seconds"]["enum"] == [2]


def test_parameters_shape():
    spec = _spec()
    params = spec["components"]["schemas"]["GuardrailParameters"]
    assert sorted(params["required"]) == ["ah", "run", "tool"]
    assert params["properties"]["ah"]["pattern"] == "^[0-9a-f]{16}$"
