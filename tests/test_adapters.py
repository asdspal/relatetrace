"""Adapter contract tests: every registered adapter satisfies one contract.

The toy fixture adapter (D-106) proves the interface is format-agnostic;
the openinference adapter is the real-world consumer (R-101).
"""
import json

import pytest

from relatetrace.adapters import ADAPTERS, AdapterError, adapt, detect


def _otlp_doc(spans, trace_id="aa" * 16):
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": []},
                "scopeSpans": [{"scope": {}, "spans": spans}],
            }
        ]
    }


def _span(attrs, **over):
    span = {
        "traceId": over.pop("trace_id", "aa" * 16),
        "spanId": over.pop("span_id", "bb" * 8),
        "name": over.pop("name", "op"),
        "startTimeUnixNano": "1700000000000000000",
        "endTimeUnixNano": "1700000001000000000",
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attrs.items()],
        "status": {"code": 1},
    }
    span.update(over)
    return span


# ---------- contract tests over every adapter ----------


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_adapter_has_disclosure_table(name):
    adapter = ADAPTERS[name]
    table = adapter.disclosure()
    assert table, f"{name}: disclosure table empty"
    for row in table:
        assert set(row) >= {"source_field", "canonical_field", "lossless"}
        assert isinstance(row["lossless"], bool)


@pytest.mark.parametrize("name", sorted(ADAPTERS))
def test_adapter_rejects_garbage(name):
    with pytest.raises((AdapterError, ValueError)):
        adapt({"not": "traces"}, adapter=name)


# ---------- detection ----------


def test_detect_native_when_relate_run_id_present():
    doc = _otlp_doc([_span({"relate.run.id": "run-1", "relate.span.kind": "tool"})])
    assert detect(doc) == "native"


def test_detect_openinference_for_real_otlp():
    doc = _otlp_doc([_span({"openinference.span.kind": "LLM"})])
    assert detect(doc) == "otlp_openinference"


# ---------- openinference mapping ----------


def test_openinference_run_id_is_trace_id():
    doc = _otlp_doc([_span({"openinference.span.kind": "LLM"}, trace_id="ab" * 16)])
    spans, claims, constraints = adapt(doc, adapter="otlp_openinference")
    assert spans[0]["run_id"] == "ab" * 16
    assert not claims and not constraints


def test_openinference_kind_mapping():
    cases = {"LLM": "chat", "TOOL": "tool", "CHAIN": "chat", "GUARDRAIL": "verify"}
    for foreign, canonical in cases.items():
        doc = _otlp_doc([_span({"openinference.span.kind": foreign})])
        spans, _, _ = adapt(doc, adapter="otlp_openinference")
        assert spans[0]["kind"] == canonical, foreign


def test_openinference_attrs_passthrough_nothing_dropped():
    doc = _otlp_doc(
        [_span({"openinference.span.kind": "LLM", "llm.model_name": "local-stub"})]
    )
    spans, _, _ = adapt(doc, adapter="otlp_openinference")
    attrs = json.loads(spans[0]["attrs"])
    assert attrs["llm.model_name"] == "local-stub"


def test_openinference_error_status_maps():
    span = _span({"openinference.span.kind": "TOOL", "error.type": "Timeout"})
    span["status"] = {"code": 2}
    doc = _otlp_doc([span])
    spans, _, _ = adapt(doc, adapter="otlp_openinference")
    assert spans[0]["status"] == "ERROR"
    assert spans[0]["error_type"] == "Timeout"


def test_openinference_missing_span_id_rejected():
    span = _span({"openinference.span.kind": "LLM"})
    del span["spanId"]
    with pytest.raises((AdapterError, ValueError)):
        adapt(_otlp_doc([span]), adapter="otlp_openinference")
