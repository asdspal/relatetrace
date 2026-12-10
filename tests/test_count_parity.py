"""R-033: CLI node/relationship counts on the committed store equal binding counts."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import relate

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "store" / "relatetrace"

QUERIES = {
    "nodes": "MATCH (n) RETURN count(n) AS n",
    "relationships": "MATCH ()-[r]->() RETURN count(r) AS n",
}


def test_cli_counts_equal_binding_counts():
    relate_bin = shutil.which("relate")
    assert relate_bin, "relate binary missing"
    parity = {}
    connection = relate.connect(str(STORE), read_only=True)
    try:
        for name, statement in QUERIES.items():
            cli = subprocess.run(
                [relate_bin, "--database", str(STORE), "--read-only", "--json", statement],
                capture_output=True, text=True, timeout=30, check=False,
            )
            assert cli.returncode == 0, cli.stdout + cli.stderr
            cli_count = json.loads(cli.stdout)["data"][0]["n"]
            binding_count = connection.execute(statement).fetchall()[0]["n"]
            parity[name] = {"cli": cli_count, "binding": binding_count}
            assert cli_count == binding_count, (
                f"{name}: CLI {cli_count} != binding {binding_count}"
            )
    finally:
        connection.close()
    print(f"parity: {parity}")
