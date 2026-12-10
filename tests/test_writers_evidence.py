"""results/concurrency.json: three labeled arms and the OD-005 claim scope."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _evidence():
    path = ROOT / "results" / "concurrency.json"
    assert path.exists(), "results/concurrency.json does not exist"
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def test_three_arms_labeled_with_fields():
    data = _evidence()
    assert sorted(data["arms"]) == ["hot_budget_20", "hot_budget_5", "plain"]
    for label, arm in data["arms"].items():
        for key in ("acknowledged", "stored", "retried", "exhausted", "integrity", "completion", "nonce"):
            assert key in arm, (label, key)
        print(f"{label}: acked={arm['acknowledged']} stored={arm['stored']} "
              f"retried={arm['retried']} exhausted={arm['exhausted']} "
              f"integrity={arm['integrity']} completion={arm['completion']}")


def test_claim_scope_matches_od005():
    data = _evidence()
    assert sorted(data["claim_scope"]) == ["hot_budget_20", "plain"]


def test_plain_and_budget20_arms_are_150_of_150():
    data = _evidence()
    for label in ("plain", "hot_budget_20"):
        arm = data["arms"][label]
        assert arm["acknowledged"] == 150, label
        assert arm["stored"] == 150, label
        assert arm["exhausted"] == 0, label
        assert arm["integrity"] is True
        assert arm["completion"] is True
