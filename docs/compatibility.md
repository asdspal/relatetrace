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
