import ast
import copy
import json
from pathlib import Path

import oracle_pairs

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "synthetic_runs.otlp.json"


def test_expected_pair_counts():
    child_of, followed_by, _properties = oracle_pairs.expected_pairs(FIXTURE)
    assert len(child_of) == 1
    assert len(followed_by) == 13


def test_oracle_does_not_import_relatetrace():
    tree = ast.parse((ROOT / "tests" / "oracle_pairs.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not any(alias.name.startswith("relatetrace") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("relatetrace")


def test_missing_start_time_raises(tmp_path):
    data = json.loads(FIXTURE.read_text())
    broken = copy.deepcopy(data)
    broken["resourceSpans"][0]["scopeSpans"][0]["spans"][0].pop("startTimeUnixNano")
    path = tmp_path / "broken.json"
    path.write_text(json.dumps(broken))
    try:
        oracle_pairs.expected_pairs(path)
    except KeyError as exc:
        assert "startTimeUnixNano" in str(exc)
    else:
        raise AssertionError("missing startTimeUnixNano did not raise")
