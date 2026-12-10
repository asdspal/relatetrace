"""OTLP JSON mapping for RelateTrace."""
from __future__ import annotations

import hashlib
import json
import re

BLOB_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_blob_hash(value):
    if not BLOB_HASH_RE.fullmatch(value or ""):
        raise ValueError(f"blob hash must be 64 lowercase hex characters: {value!r}")
    return value


class OtlpValidationError(ValueError):
    """The OTLP document violates the RelateTrace fixture contract."""


def _value(item):
    value = item.get("value", {})
    if not value:
        return None
    return next(iter(value.values()))


def _attributes(items):
    return {item["key"]: _value(item) for item in items or []}


def _reject(span_id, field, reason="missing or invalid"):
    raise OtlpValidationError(f"span {span_id}: field {field} is {reason}")


def _canonical_args(span_id, text):
    if text is None:
        return None, None
    try:
        parsed = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        _reject(span_id, "gen_ai.tool.call.arguments", "not JSON")
    canonical = json.dumps(parsed, sort_keys=True)
    return text, hashlib.sha256(canonical.encode()).hexdigest()[:16]


def parse_otlp(doc):
    raw_spans = []
    for resource in doc.get("resourceSpans", []):
        for scope in resource.get("scopeSpans", []):
            raw_spans.extend(scope.get("spans", []))

    rows = []
    claims = {}
    constraints = {}
    for index, source in enumerate(raw_spans):
        span_id = source.get("spanId") or f"<missing:{index}>"
        for field in ("spanId", "startTimeUnixNano"):
            if not source.get(field):
                _reject(span_id, field, "missing")
        attrs = _attributes(source.get("attributes"))
        run_id = attrs.get("relate.run.id")
        if not run_id:
            _reject(span_id, "relate.run.id", "missing")
        try:
            started_ms = int(source["startTimeUnixNano"]) // 1_000_000
            ended_ms = int(source["endTimeUnixNano"]) // 1_000_000
        except (KeyError, TypeError, ValueError):
            _reject(span_id, "startTimeUnixNano", "not an integer nanosecond string")

        args, args_hash = _canonical_args(span_id, attrs.get("gen_ai.tool.call.arguments"))
        status_code = source.get("status", {}).get("code", 0)
        status = {1: "OK", 2: "ERROR"}.get(status_code, "UNSET")
        row = {
            "run_id": run_id,
            "span_id": source["spanId"],
            "parent": source.get("parentSpanId") or None,
            "agent": attrs.get("gen_ai.agent.name"),
            "kind": attrs.get("relate.span.kind"),
            "op": attrs.get("gen_ai.operation.name"),
            "tool_name": attrs.get("gen_ai.tool.name"),
            "call_id": attrs.get("gen_ai.tool.call.id"),
            "status": status,
            "error_type": attrs.get("error.type"),
            "started_ms": started_ms,
            "ended_ms": ended_ms,
            "outcome": attrs.get("relate.review.outcome"),
            "target_agent": attrs.get("relate.handoff.target_agent"),
            "args": args,
            "result": attrs.get("gen_ai.tool.call.result"),
            "args_hash": args_hash,
            "seq": None,
        }
        rows.append(row)

        for event in source.get("events", []):
            event_attrs = _attributes(event.get("attributes"))
            if event.get("name") == "relate.claim":
                for field in ("claim_id", "text", "verified"):
                    if event_attrs.get(field) is None:
                        _reject(span_id, f"relate.claim.{field}", "missing")
                if event_attrs["verified"] not in ("true", "false"):
                    _reject(span_id, "relate.claim.verified", "not the string true or false")
                key = (run_id, event_attrs["claim_id"])
                claims[key] = {
                    "run_id": run_id,
                    "span_id": span_id,
                    "claim_id": event_attrs["claim_id"],
                    "text": event_attrs["text"],
                    "verified": event_attrs["verified"],
                    "derived_from_span_id": event_attrs.get("derived_from_span_id"),
                }
            elif event.get("name") == "relate.constraint.carried":
                for field in ("constraint_id", "text"):
                    if event_attrs.get(field) is None:
                        _reject(span_id, f"relate.constraint.carried.{field}", "missing")
                key = (run_id, event_attrs["constraint_id"])
                constraint = constraints.setdefault(
                    key,
                    {
                        "run_id": run_id,
                        "constraint_id": event_attrs["constraint_id"],
                        "text": event_attrs["text"],
                        "carrier_span_ids": [],
                    },
                )
                constraint["carrier_span_ids"].append(span_id)

    grouped = {}
    run_order = []
    for row in rows:
        if row["run_id"] not in grouped:
            grouped[row["run_id"]] = []
            run_order.append(row["run_id"])
        grouped[row["run_id"]].append(row)
    ordered_rows = []
    for run_id in run_order:
        ordered = sorted(grouped[run_id], key=lambda row: (row["started_ms"], row["span_id"]))
        for seq, row in enumerate(ordered):
            row["seq"] = seq
        ordered_rows.extend(ordered)
    return ordered_rows, list(claims.values()), list(constraints.values())
