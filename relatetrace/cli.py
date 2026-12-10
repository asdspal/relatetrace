"""RelateTrace command line interface."""
from __future__ import annotations

import argparse
import json
import os
import sys

from neo4j.exceptions import DriverError

from .backends import as_runner
from .confusion import CAUTION, confusion
from .ingest import IngestExhaustedError, RunExistsError, ingest_file
from .mcp import read_cypher
from .motifs import RUN_LIST, scan_findings
from .otlp import OtlpValidationError
from .store import driver
from .writers import print_writer_summary, write_arm, write_evidence

GUARDRAIL_REQUEST_KEYS = ("run", "tool", "ah")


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
        "transactions_exhausted": stats.get("exhausted", 0),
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


def ingest(path, output_format, adapter=None) -> int:
    try:
        bolt_driver = driver()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        stats = ingest_file(path, bolt_driver, adapter=adapter)
    except OtlpValidationError as exc:
        print(f"rejected: {exc}")
        print("runs written 0. No write was made. Exit 1.")
        return 1
    except RunExistsError as exc:
        print(f"refused: run {' '.join(exc.run_ids)} already in the store. No run was written. Exit 1.")
        return 1
    except IngestExhaustedError as exc:
        print(f"exhausted: run {exc.run_id} not written after {exc.attempts} attempts. Exit 1.")
        return 1
    finally:
        bolt_driver.close()
    summary = _summary(stats)
    if output_format == "json":
        print(json.dumps(summary, sort_keys=True))
    else:
        _print_table(summary)
    return 0


MOTIF_TITLES = {
    "M1": "M1_sycophantic_consensus",
    "M2": "M2_tool_thrashing",
    "M3": "M3_unsupported_claim",
    "M4": "M4_dropped_constraint",
}


def collect_motif_output(backend, runs, labels=None):
    runner = as_runner(backend)
    if runs is None:
        runs = [row["run_id"] for row in runner(RUN_LIST)]
    runs = sorted(runs)
    findings = []
    for run_id in runs:
        findings.extend(scan_findings(backend, run_id))
    payload = {"findings": findings, "runs": runs}
    if labels is not None:
        per_run = {}
        for run_id in runs:
            row = {motif: False for motif in ("M1", "M2", "M3", "M4")}
            for finding in findings:
                if finding["run"] == run_id:
                    row[finding["motif"]] = True
            per_run[run_id] = row
        payload["confusion"] = confusion(per_run, labels)
    return payload


def motifs(output_format, runs, labels_path, store=None, read_only=False) -> int:
    labels = None
    if labels_path:
        with open(labels_path, encoding="utf-8") as handle:
            labels = json.load(handle)
    if store is not None:
        import relate

        if read_only and not os.path.exists(store):
            print(f"query failed: read-only open requires an existing database: {store}. Exit 1.", file=sys.stderr)
            return 1
        try:
            backend = relate.connect(store, read_only=read_only)
        except (OSError, RuntimeError) as exc:
            print(f"query failed: {exc}. Exit 1.", file=sys.stderr)
            return 1
        close = backend.close
    else:
        try:
            backend = driver()
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        close = backend.close
    try:
        payload = collect_motif_output(backend, runs, labels)
    except (OSError, RuntimeError, ValueError, DriverError) as exc:
        print(f"query failed: scan_findings: {exc}. Exit 1.", file=sys.stderr)
        return 1
    finally:
        close()
    if output_format == "json":
        sys.stdout.write(json.dumps(payload, sort_keys=True) + "\n")
        return 0
    return _print_motif_table(payload)


def _print_motif_table(payload):
    if "confusion" in payload:
        print(f"{'motif':27} TP  FP  TN  FN  precision  recall")
        for motif in sorted(payload["confusion"]):
            row = payload["confusion"][motif]
            tp, fp, tn, fn = row["tp"], row["fp"], row["tn"], row["fn"]
            precision = round(tp / (tp + fp), 2) if tp + fp else 0
            recall = round(tp / (tp + fn), 2) if tp + fn else 0
            print(f"{MOTIF_TITLES[motif]:27} {tp}   {fp}   {tn}   {fn}   {precision:<10} {recall}")
        print(CAUTION)
    findings = payload["findings"]
    for finding in findings:
        spans = ",".join(finding["spans"])
        window = ",".join(finding["window"]) if finding["window"] else "-"
        print(f"{finding['run']}  {finding['motif']}  spans {spans}  window {window}")
    found_runs = {finding["run"] for finding in findings}
    for run_id in payload["runs"]:
        if run_id not in found_runs:
            print(f"{run_id}   none")
    run_word = "run" if len(payload["runs"]) == 1 else "runs"
    print(f"{len(findings)} findings for {len(payload['runs'])} {run_word}. Exit 0.")
    return 0


def writers_command(writers, txs, budget, hot, out_path) -> int:
    import secrets

    try:
        bolt_driver = driver()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    nonce = secrets.token_hex(4)
    try:
        arm = write_arm(bolt_driver, writers=writers, txs=txs, budget=budget, hot=hot, nonce=nonce)
    finally:
        bolt_driver.close()
    code = print_writer_summary(arm)
    if out_path:
        artifact = {
            "nonce": arm["nonce"],
            "hot": arm["hot"],
            "budget": arm["budget"],
            "writers": [
                {key: value for key, value in row.items() if key != "span_ids"}
                for row in arm["writers"]
            ],
            "total": arm["total"],
        }
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(artifact, sort_keys=True) + "\n")
    return code


def guardrail_command(request_file) -> int:
    import re

    import jsonschema

    from .guardrail import check

    try:
        with open(request_file, encoding="utf-8") as handle:
            request = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"argument-validation error: cannot read the request file: {exc}", file=sys.stderr)
        return 2
    if not isinstance(request, dict):
        print("argument-validation error: the request file must hold one JSON object", file=sys.stderr)
        return 2
    unknown = sorted(set(request) - set(GUARDRAIL_REQUEST_KEYS))
    if unknown:
        print(f"argument-validation error: unknown request key {' '.join(unknown)}", file=sys.stderr)
        return 2
    missing = [key for key in GUARDRAIL_REQUEST_KEYS if key not in request]
    if missing:
        print(f"argument-validation error: missing request key {' '.join(missing)}", file=sys.stderr)
        return 2
    schema = {
        "type": "object",
        "required": ["run", "tool", "ah"],
        "additionalProperties": False,
        "properties": {
            "run": {"type": "string", "minLength": 1, "maxLength": 200},
            "tool": {"type": "string", "minLength": 1, "maxLength": 200},
            "ah": {"type": "string", "pattern": "^[0-9a-f]{16}$"},
        },
    }
    try:
        jsonschema.validate(request, schema)
    except jsonschema.ValidationError as exc:
        print(f"argument-validation error: {exc.message}", file=sys.stderr)
        return 2
    if not re.fullmatch(r"[0-9a-f]{16}", request["ah"]):
        print("argument-validation error: ah must be 16 lowercase hex characters", file=sys.stderr)
        return 2
    mcp_url = os.environ.get("RELATE_MCP_URL", "http://127.0.0.1:7475/mcp")
    auth = os.environ.get("RELATE_AUTH")
    if not auth:
        print("RELATE_AUTH is not set", file=sys.stderr)
        return 2
    invocations = []
    outcome = check(
        request["run"],
        request["tool"],
        request["ah"],
        mcp_url=mcp_url,
        auth=auth,
        invoke=lambda: invocations.append(1),
    )
    outcome["invocations"] = len(invocations)
    print(json.dumps(outcome, sort_keys=True))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="relatetrace")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("healthcheck")
    ingest_parser = sub.add_parser("ingest")
    ingest_parser.add_argument("file")
    ingest_parser.add_argument("--format", choices=["table", "json"], default="table")
    ingest_parser.add_argument("--adapter", default=None, help="ingest adapter name; default auto-detect")
    ingest_parser.add_argument("--bulk", default=None, metavar="STORE", help="bulk-build a NEW store via relate import instead of streaming ingest")
    motifs_parser = sub.add_parser("motifs")
    motifs_parser.add_argument("--format", choices=["table", "json"], default="table")
    motifs_parser.add_argument("--runs", default=None, help="comma-separated explicit run list")
    motifs_parser.add_argument("--labels", default=None, help="labels JSON for the confusion table")
    motifs_parser.add_argument("--store", default=None, help="open the store at PATH directly")
    motifs_parser.add_argument("--read-only", action="store_true", help="open the store read-only")
    writers_parser = sub.add_parser("writers")
    writers_parser.add_argument("--writers", type=int, default=3)
    writers_parser.add_argument("--txs", type=int, default=50)
    writers_parser.add_argument("--budget", type=int, default=20)
    writers_parser.add_argument("--hot", action="store_true")
    writers_parser.add_argument("--out", default=None)
    writers_parser.add_argument("--evidence", default=None, help="run the three arms and write the evidence JSON")
    guardrail_parser = sub.add_parser("guardrail")
    guardrail_parser.add_argument("--request-file", required=True)
    sub.add_parser("demo")
    export_parser = sub.add_parser("export")
    export_parser.add_argument("--format", choices=["explorer"], default="explorer")
    export_parser.add_argument("--database", required=True, help="store path, opened read-only")
    export_parser.add_argument("-o", "--out", required=True, help="output HTML path")
    embed_parser = sub.add_parser("embed")
    embed_parser.add_argument("--database", required=True)
    similar_parser = sub.add_parser("similar")
    similar_parser.add_argument("--database", required=True)
    similar_parser.add_argument("--span", required=True)
    similar_parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args(argv)
    if args.command == "healthcheck":
        return healthcheck()
    if args.command == "ingest":
        if args.bulk:
            from .bulk import BulkImportError, bulk_ingest
            try:
                summary = bulk_ingest(args.file, args.bulk, adapter=args.adapter)
            except BulkImportError as exc:
                print(f"bulk import failed: {exc}. Exit 1.", file=sys.stderr)
                return 1
            print(f"bulk imported {summary['spans']} spans, {summary['runs']} runs "
                  f"({summary['adapter']}) -> {args.bulk}")
            print("note: args/result stored inline in bulk stores; no ContentBlob nodes (specs S3)")
            return 0
        return ingest(args.file, args.format, adapter=args.adapter)
    if args.command == "motifs":
        runs = sorted(args.runs.split(",")) if args.runs else None
        return motifs(args.format, runs, args.labels, store=args.store, read_only=args.read_only)
    if args.command == "writers":
        if args.evidence:
            try:
                bolt_driver = driver()
            except RuntimeError as exc:
                print(str(exc), file=sys.stderr)
                return 2
            try:
                write_evidence(bolt_driver, args.evidence)
            finally:
                bolt_driver.close()
            print(f"evidence written to {args.evidence}")
            return 0
        return writers_command(args.writers, args.txs, args.budget, args.hot, args.out)
    if args.command == "guardrail":
        return guardrail_command(args.request_file)
    if args.command == "embed":
        import relate

        from .similar import embed_store
        try:
            connection = relate.connect(args.database)
            try:
                written = embed_store(connection)
            finally:
                connection.close()
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"embed failed: {exc}. Exit 1.", file=sys.stderr)
            return 1
        print(f"embedded {written} spans (deterministic lexical vectors, dim 256)")
        return 0
    if args.command == "similar":
        import relate

        from .similar import similar_spans
        try:
            connection = relate.connect(args.database, read_only=True)
            try:
                rows = similar_spans(connection, args.span, k=args.k)
            finally:
                connection.close()
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"similar failed: {exc}. Exit 1.", file=sys.stderr)
            return 1
        print(f"approximate lexical similarity to {args.span} (deterministic embedder):")
        for row in rows:
            print(f"  {row['score']:.4f}  {row['span_id']}  {row.get('kind') or ''}  {row.get('name') or ''}")
        return 0
    if args.command == "export":
        from .exporter import export_store
        try:
            export = export_store(args.database, args.out)
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"export failed: {exc}. Exit 1.", file=sys.stderr)
            return 1
        counts = export["counts"]
        print(f"exported {counts['spans']} spans, {counts['runs']} runs, "
              f"{counts['edges']} edges, {len(export['findings'])} findings -> {args.out}")
        return 0
    if args.command == "demo":
        from .demo import main as demo_main

        return demo_main()
    return 2
