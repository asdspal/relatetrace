"""The committed plain-arm measurement artifact (OD-015 item 3)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _artifact():
    path = ROOT / "results" / "plain_arm.json"
    assert path.exists(), "results/plain_arm.json does not exist"
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def test_plain_arm_artifact_counts():
    data = _artifact()
    assert data["total"]["acknowledged"] == 150
    assert data["total"]["stored"] == 150
    assert data["total"]["exhausted"] == 0
    assert len(data["writers"]) == 3
    for row in data["writers"]:
        for key in ("acknowledged", "stored", "retried", "exhausted"):
            assert key in row, key
        assert row["acknowledged"] == row["stored"] == 50
        assert row["exhausted"] == 0
    for key in ("acknowledged", "stored", "retried", "exhausted"):
        assert sum(row[key] for row in data["writers"]) == data["total"][key]
    print(f"plain arm nonce={data['nonce']} total={data['total']}")
