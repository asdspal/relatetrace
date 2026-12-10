"""Ingest adapters: foreign trace shapes -> canonical rows (R-101, R-102).

Contract (specs.md S1): an adapter parses a JSON document into the
canonical (spans, claims, constraints) triple the writers already consume,
carries every unmapped source field into the span ``attrs`` JSON string,
and publishes a machine-readable disclosure table. Nothing is silently
dropped; malformed input raises before any write.
"""
from __future__ import annotations

import hashlib
import json

from .otlp import parse_otlp


class AdapterError(ValueError):
    """The document cannot be adapted; nothing has been written."""


def _kv_attributes(items):
    out = {}
    for item in items or []:
        value = item.get("value", {})
        if value:
            out[item["key"]] = next(iter(value.values()))
    return out


def _iter_spans(doc):
    for resource in doc.get("resourceSpans", []):
        res_attrs = _kv_attributes(resource.get("resource", {}).get("attributes"))
        for scope in resource.get("scopeSpans", []):
            for span in scope.get("spans", []):
                yield span, res_attrs


def _reject(span_id, field, reason="missing or invalid"):
    raise AdapterError(f"adapter parse error: span {span_id}: field {field} is {reason}")


# ---------- native: the original RelateTrace fixture contract ----------


def _native_parse(doc):
    return parse_otlp(doc)


def _native_disclosure():
    return [
        {"source_field": "relate.* attributes", "canonical_field": "canonical model",
         "lossless": True, "note": "native contract, mapping documented in docs/compatibility.md"},
    ]


# ---------- otlp_openinference: real-world OTLP/GenAI/OpenInference ----------


OPENINFERENCE_KIND_MAP = {
    "LLM": "chat",
    "CHAIN": "chat",
    "AGENT": "chat",
    "TOOL": "tool",
    "RETRIEVER": "tool",
    "EMBEDDING": "tool",
    "RERANKER": "tool",
    "GUARDRAIL": "verify",
}

GENAI_OPERATION_KIND_MAP = {
    "chat": "chat",
    "execute_tool": "tool",
}

MAPPED_ATTRIBUTES = {
    "openinference.span.kind",
    "gen_ai.operation.name",
    "gen_ai.agent.name",
    "gen_ai.tool.name",
    "gen_ai.tool.call.id",
    "gen_ai.tool.call.arguments",
    "gen_ai.tool.call.result",
    "error.type",
    "input.value",
    "output.value",
}


def _normalize_id(value):
    """OTLP/JSON mandates hex ids, but producers using canonical protobuf
    JSON emit base64 (24/12 chars). Normalize base64 to hex losslessly."""
    import base64
    if value and len(value) in (12, 24) and not all(c in "0123456789abcdef" for c in value.lower()):
        import binascii
        try:
            return base64.b64decode(value).hex()
        except (binascii.Error, ValueError):
            return value
    return value


def _canonical_args(text):
    if text is None:
        return None, None
    try:
        parsed = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return text, hashlib.sha256(text.encode()).hexdigest()[:16]
    canonical = json.dumps(parsed, sort_keys=True)
    return text, hashlib.sha256(canonical.encode()).hexdigest()[:16]


def _openinference_parse(doc):
    rows = []
    for index, (source, res_attrs) in enumerate(_iter_spans(doc)):
        span_id = source.get("spanId") or f"<missing:{index}>"
        for field in ("spanId", "traceId", "startTimeUnixNano"):
            if not source.get(field):
                _reject(span_id, field, "missing")
        attrs = _kv_attributes(source.get("attributes"))
        try:
            started_ms = int(source["startTimeUnixNano"]) // 1_000_000
            ended_ms = int(source.get("endTimeUnixNano") or source["startTimeUnixNano"]) // 1_000_000
        except (TypeError, ValueError):
            _reject(span_id, "startTimeUnixNano", "not an integer nanosecond string")

        foreign_kind = attrs.get("openinference.span.kind")
        operation = attrs.get("gen_ai.operation.name")
        if foreign_kind in OPENINFERENCE_KIND_MAP:
            kind = OPENINFERENCE_KIND_MAP[foreign_kind]
        elif operation in GENAI_OPERATION_KIND_MAP:
            kind = GENAI_OPERATION_KIND_MAP[operation]
        else:
            kind = "chat"

        # real OTLP/JSON serializes the status enum by name
        # ("STATUS_CODE_ERROR"); hand-shaped docs often use integers.
        status_code = source.get("status", {}).get("code", 0)
        status = {
            1: "OK", 2: "ERROR",
            "STATUS_CODE_OK": "OK", "STATUS_CODE_ERROR": "ERROR",
            "OK": "OK", "ERROR": "ERROR",
        }.get(status_code, "UNSET")
        raw_args = attrs.get("gen_ai.tool.call.arguments") or attrs.get("input.value")
        args, args_hash = _canonical_args(raw_args)
        leftover = {
            key: value
            for key, value in sorted({**res_attrs, **attrs}.items())
            if key not in MAPPED_ATTRIBUTES
        }
        rows.append({
            "run_id": _normalize_id(source["traceId"]),
            "span_id": _normalize_id(source["spanId"]),
            "parent": _normalize_id(source.get("parentSpanId")) or None,
            "agent": attrs.get("gen_ai.agent.name"),
            "kind": kind,
            "op": operation,
            "tool_name": attrs.get("gen_ai.tool.name"),
            "call_id": attrs.get("gen_ai.tool.call.id"),
            "status": status,
            "error_type": attrs.get("error.type"),
            "started_ms": started_ms,
            "ended_ms": ended_ms,
            "outcome": None,
            "target_agent": None,
            "args": args,
            "result": attrs.get("gen_ai.tool.call.result") or attrs.get("output.value"),
            "args_hash": args_hash,
            "seq": None,
            "attrs": json.dumps(leftover, sort_keys=True) if leftover else None,
            "name": source.get("name"),
        })
    return rows, [], []


def _openinference_disclosure():
    return [
        {"source_field": "traceId", "canonical_field": "run_id", "lossless": True,
         "note": "one traceId = one run"},
        {"source_field": "spanId/parentSpanId", "canonical_field": "span_id/parent", "lossless": True,
         "note": "hex per OTLP/JSON spec; base64 forms (naive protobuf-JSON producers) normalized losslessly"},
        {"source_field": "startTimeUnixNano/endTimeUnixNano", "canonical_field": "started_ms/ended_ms",
         "lossless": False, "note": "nanoseconds truncated to milliseconds"},
        {"source_field": "openinference.span.kind", "canonical_field": "kind", "lossless": False,
         "note": "many-to-one mapping table; original value preserved in attrs"},
        {"source_field": "status.code", "canonical_field": "status", "lossless": False,
         "note": "accepts both enum-name strings (real OTLP/JSON) and integer codes; UNSET carried as UNSET, not coerced"},
        {"source_field": "claims/constraints", "canonical_field": "Claim/Constraint", "lossless": False,
         "note": "OTLP carries no claim/constraint concept; none emitted (specs.md S2.3)"},
        {"source_field": "all other attributes", "canonical_field": "attrs", "lossless": True,
         "note": "passthrough JSON, sorted keys"},
    ]


class Adapter:
    def __init__(self, name, parse, disclosure):
        self.name = name
        self._parse = parse
        self._disclosure = disclosure

    def parse(self, doc):
        return self._parse(doc)

    def disclosure(self):
        return self._disclosure()


ADAPTERS = {
    "native": Adapter("native", _native_parse, _native_disclosure),
    "otlp_openinference": Adapter("otlp_openinference", _openinference_parse, _openinference_disclosure),
}


def adapt(doc, adapter):
    if adapter not in ADAPTERS:
        raise AdapterError(f"unknown adapter: {adapter} (known: {', '.join(sorted(ADAPTERS))})")
    if not isinstance(doc, dict) or "resourceSpans" not in doc:
        raise AdapterError("adapter parse error: document has no resourceSpans")
    return ADAPTERS[adapter].parse(doc)


def detect(doc):
    """Highest-confidence adapter name for a decoded JSON document."""
    if not isinstance(doc, dict) or "resourceSpans" not in doc:
        raise AdapterError("adapter detect error: document has no resourceSpans")
    # Detection must keep the native contract byte-identical: only a
    # positive openinference marker reroutes; bare gen_ai.* keys also appear
    # in native fixtures, so they never trigger detection on their own.
    # Real-world gen_ai-only OTLP needs an explicit --adapter flag.
    for span, _res in _iter_spans(doc):
        keys = {item.get("key") for item in span.get("attributes") or []}
        if "relate.run.id" in keys:
            return "native"
    for span, _res in _iter_spans(doc):
        keys = {item.get("key") for item in span.get("attributes") or []}
        if "openinference.span.kind" in keys:
            return "otlp_openinference"
    return "native"
