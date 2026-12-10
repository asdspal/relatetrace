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

Skeleton sentence; content lands in the setup section.

## Demo

Skeleton sentence; content lands in the demo section.

## Store

Skeleton sentence; content lands in the store section.

## AI tool use

Skeleton sentence; content lands in the AI-use section.

## Third-party tools

Skeleton sentence; content lands in the tools section.

## Limitations

Skeleton sentence; content lands in the limitations section.

## Telemetry

Skeleton sentence; content lands in the telemetry section.
