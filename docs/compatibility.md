# Ingest compatibility scope

## The fixture contract

The ingest reads OTLP JSON in the shape of the synthetic fixture
`fixtures/synthetic_runs.otlp.json`. That fixture is synthetic: it was generated
by `scripts/make_fixtures.py` for this project, and it is the only trace shape
the ingest is tested against. This set of rules is the fixture contract.

## Attributes the ingest reads

Per span: `spanId`, `parentSpanId`, `startTimeUnixNano`, `endTimeUnixNano`,
`relate.run.id`, `gen_ai.operation.name`, `gen_ai.agent.name`,
`relate.span.kind`, `gen_ai.tool.name`, `gen_ai.tool.call.id`,
`gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`, `error.type`,
`relate.review.outcome`, `relate.handoff.target_agent`, and the span events
`relate.claim` and `relate.constraint.carried`.

## Rules that reject a file

Whole-file validation rejects the file before any write when a span is missing
`spanId`, `startTimeUnixNano`, or `relate.run.id`; when a claim lacks
`claim_id`, `text`, or a `verified` value of the string `true` or `false`; when
a constraint event lacks `constraint_id` or `text`; or when tool call arguments
are not JSON.

## What is not claimed

The scope limit is that real-trace compatibility is untested. Stage 1 searched for an external GenAI
trace in this shape and found none, and stage 3 did not repeat the search. The
OD-004 fallback applies: the ingest claim is narrowed to the fixture contract,
and no compatibility with any other trace producer is claimed. A trace from a
real agent framework may use different attribute names or event shapes, and
whether the ingest accepts such a trace is unknown until one is tested.

<!-- GENERATED adapter disclosure: scripts/gen_compatibility.py -->

## Adapter disclosure tables

Generated from the adapters' machine-readable disclosure tables.

### `native`

| source field | canonical field | lossless | note |
|---|---|---|---|
| relate.* attributes | canonical model | yes | native contract, mapping documented in docs/compatibility.md |

### `otlp_openinference`

| source field | canonical field | lossless | note |
|---|---|---|---|
| traceId | run_id | yes | one traceId = one run |
| spanId/parentSpanId | span_id/parent | yes | hex per OTLP/JSON spec; base64 forms (naive protobuf-JSON producers) normalized losslessly |
| startTimeUnixNano/endTimeUnixNano | started_ms/ended_ms | no | nanoseconds truncated to milliseconds |
| openinference.span.kind | kind | no | many-to-one mapping table; original value preserved in attrs |
| status.code | status | no | accepts both enum-name strings (real OTLP/JSON) and integer codes; UNSET carried as UNSET, not coerced |
| claims/constraints | Claim/Constraint | no | OTLP carries no claim/constraint concept; none emitted (specs.md S2.3) |
| all other attributes | attrs | yes | passthrough JSON, sorted keys |

### `who_when`

| source field | canonical field | lossless | note |
|---|---|---|---|
| question_ID | run_id | yes | run identity is split:question_ID - the two splits execute the SAME questions with different systems, so the bare question_ID is not unique |
| message index | span_id/seq | yes | positional id synthesized deterministically; order is the log order |
| name | agent | yes | direct; hand-crafted variant carries no name key - role is the identity ("Orchestrator (thought)"), full role preserved in attrs |
| name == Computer_terminal | kind | no | heuristic: terminal messages -> tool, everything else -> chat; the log carries no operation typing |
| (absent) | status | no | conversation logs carry NO error status; every span is UNSET. Error-dependent motifs structurally cannot fire |
| (absent) | started_ms/ended_ms | no | SYNTHETIC positional timestamps (seq * 1000ms); the log has no clock. Time-window motifs measure position, not time |
| (absent) | parent/CHILD_OF | no | flat log, no hierarchy; only FOLLOWED_BY chain edges exist |
| (absent) | Claim/Constraint | no | no claim/constraint concept; claim-dependent motifs cannot fire |
| content/role | attrs | yes | full message text preserved in attrs, nothing dropped |

The `otlp_openinference` adapter ingests real OTLP/JSON (verified against an SDK-generated fixture, `tests/fixtures/otlp/sdk_generated.otlp.json`). It emits no claims or constraints: OTLP carries no such concept, so claim-dependent motifs structurally cannot fire on pure OTLP input.

<!-- /GENERATED -->
