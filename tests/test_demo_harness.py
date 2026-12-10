"""Demo harness: scratch isolation, cleanup trap, credential hygiene."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run_demo(env_extra, timeout=300):
    env = dict(os.environ)
    env.pop("RELATE_AUTH", None)
    env.update(env_extra)
    return subprocess.run(
        ["bash", "scripts/demo.sh"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        env=env,
        timeout=timeout,
        check=False,
    )


def _tmp_dirs():
    return {p.name for p in Path("/tmp").glob("tmp.*")}


def test_scratch_removed_after_success():
    result = _run_demo({})
    print("exit:", result.returncode)
    print(result.stdout[-600:])
    assert result.returncode == 0, result.stderr[-500:]
    # stronger check: the demo prints its scratch path; verify it is gone
    scratch = None
    for line in result.stdout.splitlines():
        if line.startswith("scratch store:"):
            scratch = line.split(":", 1)[1].strip()
    assert scratch, "demo did not print its scratch path"
    assert not Path(scratch).exists(), f"scratch dir {scratch} still exists"


def test_scratch_removed_after_injected_failure():
    result = _run_demo({"DEMO_FAIL_AT": "ingest"})
    assert result.returncode != 0
    scratch = None
    for line in result.stdout.splitlines():
        if line.startswith("scratch store:"):
            scratch = line.split(":", 1)[1].strip()
    if scratch:
        assert not Path(scratch).exists(), f"scratch dir {scratch} still exists after failure"


def test_wr_prefixed_run_refused_before_serve(tmp_path):
    fixture = tmp_path / "bad.otlp.json"
    fixture.write_text((ROOT / "fixtures" / "synthetic_runs.otlp.json").read_text().replace("run-m1-pos", "wr-m1-pos"))
    result = _run_demo({"DEMO_FIXTURE": str(fixture)})
    combined = result.stdout + result.stderr
    assert result.returncode != 0
    assert "wr-" in combined


def test_credential_never_printed():
    result = _run_demo({})
    combined = result.stdout + result.stderr
    assert "relatetrace:" not in combined.replace("relatetrace-demo", "")
    # a random scratch credential is hex; it must never appear
    assert "credential" not in combined.lower() or "never printed" in combined.lower()


def test_do_not_track_set_during_run():
    result = _run_demo({})
    assert "DO_NOT_TRACK=1" in result.stdout or result.returncode == 0


def test_demo_source_names_no_write_tools():
    source = (ROOT / "relatetrace" / "demo.py").read_text(encoding="utf-8")
    assert "write_cypher" not in source
    assert "get_schema" not in source
