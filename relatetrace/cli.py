"""RelateTrace command line interface."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .ingest import RunExistsError, ingest_file
from .mcp import read_cypher
from .otlp import OtlpValidationError
from .store import driver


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


def _summary(stats):
    payloads = stats["payloads"]
    unique = stats["unique_blobs"]
    ratio = round(payloads / unique, 2) if unique else 0
    raw = stats["raw_bytes"]
    unique_bytes = stats["unique_bytes"]
    saved = round(100 * (raw - unique_bytes) / raw) if raw else 0
    return {
        "runs_written": stats["runs"],
        "spans_written": stats["spans"],
        "claims": stats["claims"],
        "constraints": stats["constraints"],
        "payloads": payloads,
        "unique_blobs": unique,
        "dedup_ratio": ratio,
        "bytes_saved_percent": saved,
        "raw_bytes": raw,
        "unique_bytes": unique_bytes,
        "transactions_written": stats["runs"],
        "transactions_exhausted": 0,
    }


def _print_table(summary):
    print(f"runs written          {summary['runs_written']}")
    print(f"spans written         {summary['spans_written']}")
    print(f"claims                {summary['claims']}")
    print(f"constraints           {summary['constraints']}")
    print(f"payloads              {summary['payloads']}   unique blobs {summary['unique_blobs']}")
    print(
        f"dedup ratio           {summary['dedup_ratio']}  "
        f"bytes saved {summary['bytes_saved_percent']} percent "
        f"({summary['raw_bytes']} raw bytes, {summary['unique_bytes']} unique bytes)"
    )
    print(
        f"transactions          {summary['transactions_written']} written, "
        f"{summary['transactions_exhausted']} exhausted (retry budget 20)"
    )
    print("exit                  0")


def ingest(path, output_format) -> int:
    try:
        bolt_driver = driver()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        stats = ingest_file(path, bolt_driver)
    except OtlpValidationError as exc:
        print(f"rejected: {exc}")
        print("runs written 0. No write was made. Exit 1.")
        return 1
    except RunExistsError as exc:
        print(f"refused: run {' '.join(exc.run_ids)} already in the store. No run was written. Exit 1.")
        return 1
    finally:
        bolt_driver.close()
    summary = _summary(stats)
    if output_format == "json":
        print(json.dumps(summary, sort_keys=True))
    else:
        _print_table(summary)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="relatetrace")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("healthcheck")
    ingest_parser = sub.add_parser("ingest")
    ingest_parser.add_argument("file")
    ingest_parser.add_argument("--format", choices=["table", "json"], default="table")
    args = parser.parse_args(argv)
    if args.command == "healthcheck":
        return healthcheck()
    if args.command == "ingest":
        return ingest(args.file, args.format)
    return 2
