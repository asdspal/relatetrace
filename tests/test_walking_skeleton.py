import json
import os
import subprocess
import sys

from conftest import port_open


def test_walking_skeleton(relate_server):
    env = os.environ.copy()
    env["RELATE_MCP_URL"] = relate_server.mcp_url
    env["RELATE_AUTH"] = relate_server.auth
    result = subprocess.run(
        [sys.executable, "-m", "relatetrace", "healthcheck"],
        text=True,
        capture_output=True,
        env=env,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    assert {"one": 1} in rows
    assert {"value": 1} in rows
    relate_server.stop()
    assert not port_open(relate_server.mcp_port)
