"""RelateTrace command line interface."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .mcp import read_cypher


def healthcheck() -> int:
    url = os.environ.get("RELATE_MCP_URL", "http://127.0.0.1:7475/mcp")
    auth = os.environ.get("RELATE_AUTH")
    if not auth:
        print("RELATE_AUTH is not set", file=sys.stderr)
        return 2
    try:
        constant = read_cypher(url, auth, "RETURN 1 AS one", timeout_s=2.0)
        marker = read_cypher(
            url,
            auth,
            "MATCH (m:SkeletonMarker {name: 'skeleton'}) RETURN m.value AS value",
            timeout_s=2.0,
        )
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"healthcheck failed: {exc}", file=sys.stderr)
        return 1
    for row in constant.get("rows", []):
        print(json.dumps(row, sort_keys=True))
    for row in marker.get("rows", []):
        print(json.dumps(row, sort_keys=True))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="relatetrace")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("healthcheck")
    args = parser.parse_args(argv)
    if args.command == "healthcheck":
        return healthcheck()
    return 2
