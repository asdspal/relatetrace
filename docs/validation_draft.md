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

## Tier 3 - Exgentic large scale: 241,473 spans bulk-ingested, zero rejections

End-to-end pass on Exgentic agent-llm-traces-v2:

- phase 1: streaming conversion through the strict otlp_openinference
  adapter - 10,056 runs / 241,473 spans in 17.2 min (~233 spans/sec
  sustained), ZERO adapter errors, memory bounded throughout
- phase 2: single relate import of 36.3GB canonical CSVs in 30 minutes,
  peak 5.2GB RSS, exit 0, ZERO rejected rows; 9.7GB store on disk
- quadratic payload confirmed: 230MB compressed source canonicalizes to
  36.3GB - real gen_ai instrumentation embeds cumulative message history
  in every span; storage cost is quadratic in session length. Any
  observability backend pays this. It is the strongest argument for
  content-addressed payload architecture.
- TOTAL dangling parentage: 241,473 of 241,473 spans (100%) reference a
  parent span that the corpus's chat-only filtering removed. Hierarchy is
  absent from this dataset by data truth, not processing error. Any tool
  ingesting filtered corpora must handle this or crash - as relate import
  correctly did before the closure fix.
- ground truth: 10,056 runs with success labels (58% success, 4,227
  failed), across 6 benchmarks - enables the failure-signature
  correlation analysis (results in failure_signatures.json)

## What this validation does NOT claim

- No detection-accuracy claims on unlabeled data (medium/large tiers test
  throughput and correctness of ingestion, not detection)
- No claim/constraint motif evaluation anywhere: no public dataset carries
  these concepts; they remain validated only on synthetic fixtures
- CC-BY-NC data is evaluation-only, never redistributed in the repo
