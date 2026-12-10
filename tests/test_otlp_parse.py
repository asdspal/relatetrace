import copy
import hashlib
import json

import pytest

from relatetrace.otlp import parse_otlp


def av(value):
    return {"stringValue": value}


def span(span_id="s1", run="r1", start="1000000000000", args='{"b": 2, "a": 1}'):
    return {
        "traceId": run,
        "spanId": span_id,
        "parentSpanId": "",
        "name": "execute_tool tool",
        "kind": 1,
        "startTimeUnixNano": start,
        "endTimeUnixNano": "1000100000000",
        "attributes": [
            {"key": "gen_ai.operation.name", "value": av("execute_tool")},
            {"key": "gen_ai.agent.name", "value": av("agent")},
            {"key": "relate.span.kind", "value": av("tool")},
            {"key": "relate.run.id", "value": av(run)},
            {"key": "gen_ai.tool.name", "value": av("tool")},
            {"key": "gen_ai.tool.call.id", "value": av("c1")},
            {"key": "gen_ai.tool.call.arguments", "value": av(args)},
        ],
        "status": {"code": 1},
        "events": [],
    }


def doc(spans):
    return {"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}


def test_fixture_span_count():
    with open("fixtures/synthetic_runs.otlp.json", encoding="utf-8") as handle:
        fixture = json.load(handle)
    spans, claims, constraints = parse_otlp(fixture)
    assert len(spans) == 22
    assert len(claims) == 2
    assert len(constraints) == 2


def test_status_mapping_and_ordering_fields():
    spans, _, _ = parse_otlp(doc([span()]))
    row = spans[0]
    assert row["status"] == "OK"
    assert row["started_ms"] == 1000000
    assert row["ended_ms"] == 1000100
    assert row["seq"] == 0
    error_doc = doc([span(span_id="s2", start="1000000000001")])
    error_doc["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["status"]["code"] = 2
    assert parse_otlp(error_doc)[0][0]["status"] == "ERROR"


@pytest.mark.parametrize(
    ("mutate", "field"),
    [
        (lambda s: s.pop("spanId"), "spanId"),
        (lambda s: s.pop("startTimeUnixNano"), "startTimeUnixNano"),
        (
            lambda s: s["attributes"].remove(
                next(a for a in s["attributes"] if a["key"] == "relate.run.id")
            ),
            "relate.run.id",
        ),
    ],
)
def test_missing_identity_or_ordering_fields_rejected(mutate, field):
    bad = span()
    mutate(bad)
    with pytest.raises(ValueError, match=field) as err:
        parse_otlp(doc([bad]))
    assert "span" in str(err.value).lower()


def event(name, attrs):
    return {
        "name": name,
        "attributes": [{"key": key, "value": av(value)} for key, value in attrs.items()],
    }


def test_claim_requires_verified_and_verified_is_true_or_false_string():
    base = span()
    base["events"] = [event("relate.claim", {"claim_id": "c", "text": "t"})]
    with pytest.raises(ValueError, match="verified"):
        parse_otlp(doc([base]))
    for value in ("yes", "TRUE", "0"):
        bad = copy.deepcopy(base)
        bad["events"][0]["attributes"].append({"key": "verified", "value": av(value)})
        with pytest.raises(ValueError, match="verified"):
            parse_otlp(doc([bad]))
    good = copy.deepcopy(base)
    good["events"][0]["attributes"].append({"key": "verified", "value": av("false")})
    _, claims, _ = parse_otlp(doc([good]))
    assert claims[0]["verified"] == "false"


def test_non_json_arguments_rejected_and_hash_is_canonical_lowercase():
    with pytest.raises(ValueError, match="arguments"):
        parse_otlp(doc([span(args="not json")]))
    spans, _, _ = parse_otlp(doc([span()]))
    canonical = json.dumps(json.loads('{"b": 2, "a": 1}'), sort_keys=True)
    expected = hashlib.sha256(canonical.encode()).hexdigest()[:16]
    assert spans[0]["args_hash"] == expected
    assert spans[0]["args_hash"].islower()


def test_sequence_is_contiguous_by_started_ms_then_span_id_per_run():
    first = span("b", start="1000000000000")
    second = span("a", start="1000000000000")
    third = span("c", start="999000000000")
    spans, _, _ = parse_otlp(doc([first, second, third]))
    assert [(s["span_id"], s["seq"]) for s in spans] == [("c", 0), ("a", 1), ("b", 2)]
