# RelateTrace validation on real-world trace corpora (DRAFT - in progress)

Three-tier graduated validation: correctness at small scale, fidelity and
throughput at medium scale, bulk-path capacity at large scale. Honest-report
contract: negative results are reported, never omitted. Every dataset license
is disclosed; nothing in this document is benchmarked marketing.

## Datasets

| Tier | Dataset | Scale | License | Role |
|---|---|---|---|---|
| Small | Who&When (Zhang et al., ICML 2025 Spotlight) | 184 labeled failure tasks, 4,092 messages | MIT (repo) | labeled correctness |
| Medium | ibm-research/lmcache-agentic-traces_Otel | 767 sessions, 24,880 spans (SWE-bench/GAIA/WildClaw) | CC-BY-NC-4.0 | adapter fidelity, throughput |
| Large | Exgentic/agent-llm-traces-v2 | 10,056 runs, 6 benchmarks | (verify at publish) | bulk capacity, scale ceiling |

## Tier 1 - Who&When: the honest structural zero

184/184 tasks ingested, 4,092/4,092 spans, zero errors, 6.25s.
Motif findings across all 184 runs: ZERO. Agent-attribution hits: 0. Step hits: 0.

This is the correct structural outcome, not a pipeline failure (positive
control: the demo store yields its 4 seeded findings through the same scan).
Conversation logs carry none of the four signal classes the motifs detect:
no error status (M1 dead), no tool arguments (M2 dead), no claims (M3 dead),
no constraints or handoffs (M4 dead). The Who&When task itself is different
from detection: it is attribution GIVEN a known failure. Context from the
paper: the best LLM-based attribution methods reach only 53.5% accuracy at
agent level and 14.2% at step level on this same data - the task is hard for
everyone, and content-only logs are the root cause.

The dataset's own lesson is RelateTrace's thesis: deterministic detection
requires runtime instrumentation, not conversation scraping.

Format discoveries (encoded in the who_when adapter's disclosure table):
- hand-crafted split schema differs: no name key; role IS the agent identity
- run identity is split:question_ID - both splits execute the SAME questions
  with different systems; the bare question_ID is not unique

## Tier 2 - IBM OTel medium scale: exact parity, real throughput

24,880/24,880 spans, 767/767 runs, zero ingest errors, EXACT count parity.
24,113 FOLLOWED_BY edges (exactly spans - runs; chain topology correct).
170 spans/sec sustained with fat attrs payloads; peak RSS ~550MB;
store ~1GB on disk; motif scan of all 767 runs in 6.5s (8.4ms/run).

Fidelity finding: the dataset is *labeled* OTel but diverges from the
OTLP/JSON spec four ways (non-hex ids, ISO timestamps, nested attribute
objects, no status/parent fields). The strict adapter correctly rejects it
raw; normalization is an explicit documented pre-pass. sha256-truncated hex
ids: zero collisions across all 24,880 spans.

Zero motif findings here too - structurally correct: chat-only spans,
all status absent -> UNSET. Detection claims are not made for this data.

## Tier 3 - Exgentic large scale (RUNNING - results pending)

Findings already established before import completes:

1. Quadratic payload: real-world gen_ai instrumentation embeds the cumulative
   message history in EVERY span. 241,473 spans canonicalize to ~36GB of CSV
   from a 230MB compressed source - storage cost is quadratic in session
   length. Any observability backend pays this; it is a finding users need
   to hear, and it motivates content-addressed payload architecture.

2. Phase 1 conversion throughput: 10,056 runs / 241,473 spans through the
   real strict adapter in 17.8 minutes (226 spans/sec sustained), zero
   adapter errors, memory bounded.

3. Dangling parentage: the corpus is filtered to chat-only spans, so
   parent_span_id references point at removed scaffold spans. Referential
   closure enforced at ingest (dangling reference dropped, counted,
   disclosed) - a real property of filtered trace corpora that any
   import pipeline must handle.

4. Duplicate traces exist in the published corpus (same session exported
   more than once); deduplicated by trace id, count disclosed.

5. Tooling ergonomics observation (for relate upstream, not a defect in
   scope here): relate import processed ~15 minutes before failing on the
   first dangling row; up-front validation would be cheaper.

## What this validation does NOT claim

- No detection-accuracy claims on unlabeled data (medium/large tiers test
  throughput and correctness of ingestion, not detection)
- No claim/constraint motif evaluation anywhere: no public dataset carries
  these concepts; they remain validated only on synthetic fixtures
- CC-BY-NC data is evaluation-only, never redistributed in the repo
