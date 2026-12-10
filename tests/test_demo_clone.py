"""T-004: demo runs green from a fresh clone of the remote (verification)."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_demo_from_clean_clone():
    url = os.environ.get("RELATETRACE_CLONE_URL")
    if not url:
        import pytest

        pytest.skip("RELATETRACE_CLONE_URL not set")
    assert url.startswith("https://"), "clone URL must be https, never a local path"
    tmp = tempfile.mkdtemp(prefix="relatetrace-demo-clone-")
    try:
        clone = subprocess.run(
            ["git", "clone", "--quiet", url, str(Path(tmp) / "relatetrace")],
            capture_output=True, text=True, timeout=300, check=False,
        )
        assert clone.returncode == 0, clone.stderr[-300:]
        work = Path(tmp) / "relatetrace"
        # follow the README setup in the clone: venv plus pinned install
        setup = subprocess.run(
            ["bash", "-c",
             ("python3 -m venv .venv && . .venv/bin/activate && "
              "pip install -q -r requirements.txt -r requirements-dev.txt")],
            capture_output=True, text=True, cwd=work, timeout=600, check=False,
        )
        assert setup.returncode == 0, f"README setup failed in clone: {setup.stderr[-400:]}"
        results_dir = Path(tmp) / "results"
        env = {
            "PATH": f"{Path.home()}/.local/bin:/usr/local/bin:/usr/bin:/bin",
            "HOME": str(Path.home()),
            "RELATETRACE_RESULTS_DIR": str(results_dir),
        }
        demo = subprocess.run(
            ["env", "-i", *sorted(f"{k}={v}" for k, v in env.items()), "bash", "scripts/demo.sh"],
            capture_output=True, text=True, cwd=work, timeout=300, check=False,
        )
        assert demo.returncode == 0, (
            f"demo failed in clean clone: {demo.stdout[-300:]}{demo.stderr[-300:]}"
        )
        demo_json = results_dir / "demo.json"
        assert demo_json.exists(), "demo did not write results/demo.json"
        data = json.loads(demo_json.read_text())
        assert data["outcomes"]["guardrail_block"]["passed"]
        print("clean-clone demo exit 0, demo.json written, outcomes pass")
    finally:
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)
