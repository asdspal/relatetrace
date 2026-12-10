"""Read-only checks for the public GitHub repository and the relate topic."""
from __future__ import annotations

import json
import os
import urllib.request

import pytest

REPO = os.environ.get("RELATETRACE_REPO", "")


def get(url):
    request = urllib.request.Request(
        url, headers={"Accept": "application/vnd.github+json"}
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 200
        return json.loads(response.read().decode())


pytestmark = pytest.mark.skipif(not REPO, reason="RELATETRACE_REPO is not set")


def test_repository_is_public():
    repo = get(f"https://api.github.com/repos/{REPO}")
    assert repo["private"] is False


def test_repository_has_relate_topic():
    topics = get(f"https://api.github.com/repos/{REPO}/topics")
    assert "relate" in topics["names"]
