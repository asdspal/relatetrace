"""T-007: commit dates inside the contest period (verification)."""
from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPEN_DATE = datetime(2026, 11, 11, tzinfo=timezone.utc)
CLOSE = datetime.fromisoformat("2026-12-12T02:00:00+00:00")


def git_dates():
    result = subprocess.run(
        ["git", "log", "--format=%cI", "--reverse"],
        capture_output=True, text=True, cwd=ROOT, timeout=30, check=True,
    )
    return [datetime.fromisoformat(line.strip()) for line in result.stdout.splitlines()]


def test_first_commit_on_or_after_open():
    dates = git_dates()
    first = dates[0]
    print(f"first commit: {first.isoformat()}")
    assert first >= OPEN_DATE, f"first commit {first} before contest open"


def test_head_before_close():
    result = subprocess.run(
        ["git", "log", "-1", "--format=%cI"],
        capture_output=True, text=True, cwd=ROOT, timeout=30, check=True,
    )
    head = datetime.fromisoformat(result.stdout.strip())
    print(f"HEAD commit: {head.isoformat()}, close: {CLOSE.isoformat()}")
    assert head < CLOSE, f"HEAD {head} is after the submission close — report to operator"
