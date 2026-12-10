import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "make_fixtures.py"
EXPECTED = {
    "synthetic_runs.otlp.json": "b6e448d1f819bafbaab2096921869caa2d2622837d88e9e59b119a52fdd38432",
    "synthetic_runs.labels.json": "88e4c058dccc9d2ecd3bc35215ed150af079fd27ec4f738b90ebfef443c8a330",
    "m2_window_boundary.otlp.json": "957c5cb49a11fec221294aa1bd3c68c02ea34b81897f03541501861ca8e941d0",
    "m2_window_boundary.labels.json": "e8ef458a359025e7eddca3d76e46ac1761f600be2c2ce5c04e3db2767ee799a9",
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_committed_fixture_hashes():
    for name, expected in EXPECTED.items():
        assert digest(ROOT / "fixtures" / name) == expected


def test_regeneration_matches_committed_bytes(tmp_path):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--out-dir", str(tmp_path)],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for name in EXPECTED:
        assert (tmp_path / name).read_bytes() == (ROOT / "fixtures" / name).read_bytes()


def test_generator_has_no_randomness():
    text = SCRIPT.read_text()
    assert "import random" not in text
    assert "random." not in text
