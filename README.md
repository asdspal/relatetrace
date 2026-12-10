# RelateTrace

A local forensic debugger for multi-agent runs, built on Relate.

## Relate mode and reason

RelateTrace uses Relate as a **directory store** with the Parquet codec,
committed under `store/relatetrace/` (D-002). The reason for the directory
mode: a directory store admits several read-only opens beside the single
writable process, so the committed store can be inspected read-only while a
server is live. A `.rl` bundle is exclusive — stage 1 measured `storage
locked` when one was opened beside its server — so it cannot serve as the
committed, inspectable artifact.

All writes go through one `relate serve --bolt` process (D-003). The engine
refuses a second writable open of the same store (`storage locked`), so the
single-writer discipline is enforced by the store itself rather than by
convention. Ingest, the writer clients, and the demo write through Bolt to
that one server; the CLI and the demo tail read the store read-only.

## Graph model

Runs, spans, claims, constraints, artifacts, and content blobs form a property
graph. Spans carry `run_id`, `span_id`, `seq`, `kind`, `status`, `outcome`,
`tool_name`, `args_hash`, `started_ms`, and timing fields. The stored
relationship types are `CHILD_OF`, `FOLLOWED_BY`, `EMITTED_BY`,
`DERIVED_FROM`, `CARRIES_CONSTRAINT`, `READ_BLOB`, and `WROTE_BLOB`.

Each detection query is run-bound (D-020) and deterministic. The table is
written from the query text in `relatetrace/motifs.py` and
`relatetrace/guardrail.py`:

| Query | Relationships traversed |
|---|---|
| M1 sycophantic consensus | not traversed — Span properties only (`seq`, `status`, `kind`, `outcome`) |
| M2 thrashing window | not traversed — Span properties only (`tool_name`, `args_hash`, `started_ms`, `run_id`, `kind`) |
| M3 unsupported claim | `DERIVED_FROM` (Claim to the Span it cites) |
| M4 dropped constraint | `CARRIES_CONSTRAINT` (handoff Span and later Spans of the target agent to Constraint) |
| guardrail prior failures | not traversed — Span properties only (`run_id`, `tool_name`, `args_hash`, `status`) |

`CHILD_OF`, `FOLLOWED_BY`, `READ_BLOB`, and `WROTE_BLOB` are stored for
structure and content addressing and are not traversed by M1 to M4.
`EMITTED_BY` (Claim to the Span that emitted it) is written at ingest and is
likewise not traversed by the motif queries, which reach the cited Span
through `DERIVED_FROM`.

## Setup

Requires Linux x86_64 (the platform every measurement ran on), Python 3.13,
and network access for the one-time dependency install.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
bash scripts/install_relate.sh
```

`scripts/install_relate.sh` downloads the pinned Relate 1.6.0 binary, checks
its SHA-256 against the signed sums, and installs it into `~/.local/bin`.
Network access is an install prerequisite (OD-011): after the install, the
demo and every measurement run fully offline.

## Demo

```sh
export DO_NOT_TRACK=1
bash scripts/demo.sh
```

The demo writes only to a scratch store in `/tmp` (removed on exit), ingests
the synthetic fixture through a local serve, runs contended writers, prints
the motif findings, and replays one failed tool call through the fail-closed
guardrail. It finishes with a read-only Cypher inspection of the committed
store and proves the store is byte-identical before and after. No API key,
LLM, or paid service is involved. On the build machine one run takes about
two seconds.

### Explorer export (improvements branch)

```sh
python -m relatetrace export --database store/relatetrace -o explorer.html
```

writes one self-contained HTML file: runs panel, graph canvas with the span
hierarchy, motif findings overlay, and a detail panel per span. The artifact
is byte-identical for a fixed store, carries no network references, and opens
offline in any browser.

### Real-trace ingest (improvements branch)

```sh
python -m relatetrace ingest path/to/trace.otlp.json            # auto-detect
python -m relatetrace ingest trace.json --adapter otlp_openinference
```

The `otlp_openinference` adapter ingests real OTLP/JSON (OpenTelemetry GenAI
/ OpenInference attributes): one traceId becomes one run, span kinds map
through a documented lossy table, and every unmapped attribute is preserved
in a span `attrs` property. Verified against an SDK-generated fixture
(`tests/fixtures/otlp/sdk_generated.otlp.json`, produced by the OpenTelemetry
Python SDK). Auto-detection keys on `openinference.span.kind`; gen_ai-only
documents need the explicit flag. Per-field lossless/lossy disclosure is
generated into [docs/compatibility.md](docs/compatibility.md).

## Store

The committed directory store `store/relatetrace` holds the nine synthetic
fixture runs (22 spans). It is inspectable read-only beside a live writer,
and its SHA-256 is stable across read-only opens (`results/store_hash.json`).
Concurrency evidence lives in `results/concurrency.json`.

A fresh clone can be verified end to end with the cold-clone check, which
uses only the commands above plus `git clone`:

```sh
git clone <clone-url> relatetrace
cd relatetrace
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
bash scripts/install_relate.sh
relate --database store/relatetrace --read-only --json "MATCH (s:Span) RETURN count(s) AS n"
```

The count prints 22 spans. `scripts/cold_clone_check.sh` automates exactly
these steps and prints the elapsed time.

### Concurrency claim scope

The write-completion claim is scoped to the arms that achieved it:
**150 of 150 acknowledged writes were stored, with zero exhausted
transactions, in the plain arm and the hot-counter budget-20 arm only**
(`results/concurrency.json`).
The hot-counter budget-5 arm is a different result and is reported, not
claimed: 146 of 150 acknowledged, with 110 retried operations and 4 exhausted
transactions — each named in the writers output. At budget 20, the same hot
counter retried 86 operations and exhausted none. The budget-5 outcome is
what the retry budget is for: it demonstrates exhaustion being surfaced
rather than hidden.

## AI tool use

This repository was planned and implemented with AI assistance: Devin
(Cognition) worked through the blueprint, system design, and implementation
stages — writing the tests first, the implementations, the measurements, and
this documentation — with operator review at each milestone. The product
itself makes no live model call: detection is deterministic Cypher over the
store, and the demo never calls an LLM.

## Third-party tools

- Relate 1.6.0 — the graph store, Bolt server, and MCP server under test
- relate-db — the embedded Python binding used for read-only opens
- neo4j — the Bolt driver used as the client to Relate (OD-006)
- pytest — the test runner
- ruff — linting
- PyYAML — configuration parsing
- jsonschema — fixture validation
- openapi-spec-validator — the guardrail OpenAPI contract check
- SQLite (Python standard library) — the in-memory reference database the
  schema contract test uses as an independent oracle

## Limitations

- The demo input is a synthetic fixture generated for this project (A-003).
  On the improvements branch, real OTLP/JSON ingest is verified against an
  SDK-generated fixture from the OpenTelemetry Python SDK - one producer
  shape, verified; no third-party producer validated yet. The ingest claim
  remains the fixture contract (OD-004); the adapter extends it, documented
  in [docs/compatibility.md](docs/compatibility.md). Claim-dependent
  motifs cannot fire on pure OTLP input because OTLP carries no claim or
  constraint concept.
- Span times are stored at millisecond precision (`started_ms`); spans inside
  the same millisecond order by `seq` and span ID, so windows over them are a
  precision caveat, not exact timing.
- Install needs network access once, for the pinned Python packages and the
  verified Relate binary (OD-011); everything after the install is offline.
- Memory-exhaustion behavior is untested: the bounded probe finished inside
  its 2 GiB cap, so the engine never hit pressure (`results/exhaustion.json`).
- Guardrail enforcement lives in the demo harness only (A-008): the MCP query
  supplies evidence, and the harness applies the block. Nothing enforces
  inside an agent you do not control.
- Platform scope is Linux x86_64 (A-102); no other platform was run.
- Relate `--safe` mode as documented does not enforce through the MCP path in
  Relate 1.6.0 — measured in `results/safe_mode.json` (`target_met: false`).
  Protection comes from the read-only serve instead.

## Telemetry

RelateTrace itself emits no telemetry. For the third-party tools, set
`DO_NOT_TRACK=1` before running the demo (D-013); the demo script exports it
as well. This is a configuration requirement — no claim is made about its
effect on any vendor's telemetry behavior.
