# Extension packaging spike (R-107) — verdict: YES, feasible

Date: 2026-12-10. Timeboxed investigation per specs.md S7.

## What was verified (not assumed)

`relate extension init trace-ingest-probe --lang py` + `relate extension check`
on the pinned Relate 1.6.0 binary passes all six mount stages:

```
manifest: ok (trace-ingest-probe 0.1.0, protocol 2025-06-18)
executable: ok (trace-ingest-probe.py)
spawn: ok
initialize: ok (MCP 2025-06-18, server relate 1.6.0)
notifications/initialized: ok
tools/list: ok (the shared tool table: 5 tools; the extension calls 'write_cypher')
```

## Facts that shape the design (relate repo, ADR-0429/0430/0431)

- Extensions are MCP-stdio child processes; the host owns the store and drives
  the child's write batches — the exact importer shape RelateTrace ingest has.
- The `py` scaffold generates the MCP client glue inline: no published
  dependency, Python is a first-class extension language.
- Install tiers: signed first-party channel, `--github` commit-pinned with a
  per-user trust store, `--url`/`--from` explicit trust acts. `--from DIR` is
  offline — compatible with the no-network install posture.
- `relate run <name>` dispatches; the host parses argv from the manifest's
  flag table.

## Verdict and recommended shape

YES: a `relatetrace-ingest` extension is feasible — essentially the existing
adapter layer (already pure-stdlib Python) repackaged behind the extension
manifest, so `relate run relatetrace-ingest --file trace.otlp.json` builds the
store inside the tool users already have. Distribution path: `--github`
commit-pinned releases once the repo is public.

Constraints honestly noted: the extension writes through the host's
`write_cypher` batches — it is a streaming-equivalent path, not bulk import;
the guardrail/motif verification workflow remains in the RelateTrace CLI.
No implementation commitment is made here (S7); recommended as post-contest
work after IM4 validation, since the validation results should shape what
the ingest UX promises.
