import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_pins_exact():
    assert (ROOT / "requirements.txt").read_text() == "relate-db==1.6.0\nneo4j==6.4.1\n"


def test_dev_pins_exact():
    assert (ROOT / "requirements-dev.txt").read_text() == (
        "pytest==9.2.0\n"
        "ruff==0.16.8\n"
        "PyYAML==6.0.2\n"
        "jsonschema==4.26.0\n"
        "openapi-spec-validator==0.9.0\n"
    )


def test_pip_check():
    result = subprocess.run(
        [sys.executable, "-m", "pip", "check"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
