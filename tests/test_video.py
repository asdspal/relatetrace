"""T-005: demo video at most 120 seconds, read from VIDEO_PATH."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

MAX_DURATION_S = 120.0


def test_video_duration_within_limit():
    video = os.environ.get("VIDEO_PATH")
    if not video:
        import pytest

        pytest.skip("VIDEO_PATH not set; the operator records the demo video")
    path = Path(video)
    assert path.exists(), f"video file does not exist: {video}"
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, f"ffprobe failed: {result.stderr[-200:]}"
    duration = float(result.stdout.strip())
    print(f"video duration: {duration}s (limit {MAX_DURATION_S}s)")
    assert duration <= MAX_DURATION_S, (
        f"video is {duration}s, over the {MAX_DURATION_S}s limit — operator re-records"
    )
