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
  exit 0, ZERO rejected rows; 9.7GB store on disk. The originally reported
  5.2GB import RSS is now known to be a fork/exec-inherited upper-bound
  artifact (see the structural-store measurement finding below), not a clean
  importer-only measurement
- quadratic payload mechanism confirmed, with an empirical-exponent caveat:
  230MB compressed source canonicalizes to 36.3GB because real gen_ai
  instrumentation embeds cumulative message history in every span. Within-run
  size measurements later showed strong linear history growth (the mechanism
  that makes total storage quadratic), but the finite cross-run power-law fit
  is below 2.0; see the structural-store section for exact numbers. Any
  observability backend pays this inflation. It is the strongest argument for
  content-addressed payload architecture.
- TOTAL dangling parentage: 241,473 of 241,473 spans (100%) reference a
  parent span that the corpus's chat-only filtering removed. Hierarchy is
  absent from this dataset by data truth, not processing error. Any tool
  ingesting filtered corpora must handle this or crash - as relate import
  correctly did before the closure fix.
- ground truth: 10,056 source sessions with success labels (58% success,
  4,227 failed), across 6 benchmarks. Seven sessions contain two trace ids
  each, so the graph holds 10,063 trace-level runs. This enables the
  failure-signature correlation analysis below.

## Tier 3 failure signatures: generic ERROR is null; typed errors carry signal

The failure-signature analysis ran directly over the existing 9.7GB parquet
checkpoint, read-only. It did not rebuild CSVs, reopen the store through a
server, or scan the huge `attrs`/residual `properties` text columns. Small
promoted store columns were joined to narrow nested leaf fields from the
source parquet; DuckDB ran single-threaded under a 2GB memory limit.
Measured end-to-end time 7.35s, peak RSS 579MB. Correctness checks:
241,473/241,473 spans joined, 21,388/21,388 ERROR spans exact, label join
rate 100%, zero status/name mismatches. The 1,727 early rows whose scalar
fields were only in the residual storage representation were backfilled
from the source leaf columns after the promoted rows showed zero mismatch.

Primary result is honestly negative: generic ERROR presence is not a useful
cross-benchmark failure predictor. Runs with at least one ERROR span fail
42.36% of the time versus 41.96% for runs without one (ratio 1.01;
1,100 runs with errors, 8,963 without). Error-adjacent spans are the same
signal almost exactly (ratio 1.02). Hierarchy and tool-repeat signatures are
structurally absent from this chat-only corpus: 0 CHILD_OF edges and no
`tool_name`/`args_hash` fields.

Benchmark stratification shows why no global claim is legitimate. ERROR
presence is strongly positive in SWE-bench (24.86% failure with errors vs
4.32% without, ratio 5.75), weakly positive in BrowseCompPlus (1.15x), and
neutral-to-inverse in AppWorld, tau2-airline, tau2-retail, and tau2-telecom
(ratios 0.56-0.92). Benchmark mix dominates any unstratified number.

Typed errors are more informative than the generic ERROR bit:

- `BadRequestError`: 126 affected runs; 99.21% failure vs 41.28% without
  (ratio 2.40). In SWE-bench: 98.41% vs 4.94% (ratio 19.92). In
  BrowseCompPlus: 100% vs 55.68% (ratio 1.80). Strong but narrow coverage.
- `RateLimitError`: 242 affected runs; 56.20% failure vs 41.66% without
  (ratio 1.35). Benchmark-dependent: positive in AppWorld (94.95% vs
  73.80%) and SWE-bench (12.16% vs 7.77%), neutral in BrowseCompPlus.
- `chat_error` and `Unknown` are inverse associations overall (about 24-25%
  failure with them vs about 43% without). They often represent recoverable
  model/tool interaction failures rather than terminal task failure.

Same-name adjacency (`immediate_retries` in the original feature sketch) is
not a valid retry signal here: it is constant in several benchmarks and
otherwise entangled with run length and early termination. Failed runs are
shorter on average than successful ones (22.52 vs 25.06 spans), so length
and termination bias must be controlled before making any stronger claim.

These are correlations, not causal effects or detector precision/recall.
They do show a concrete cross-run question a single-trace viewer cannot
answer, but the supportable product claim is narrow: typed error classes
carry benchmark-specific failure signal; generic ERROR presence alone does
not.


## Tier 3 graph-engine differential verification: exact analytical agreement, high memory cost

The same failure-signature analysis was rerun through the actual graph engine
over Bolt/Cypher, not through parquet scans. The store was served read-only
with writes disabled; no store files were modified. Full machine-readable
evidence, including exact argv, query text, timings, RSS samples, errors, and
cell-level diffs, is in `results/validation/graph_verification.json`.

Capacity measurement is the uncomfortable part. The Bolt port opened in
0.102s at only 0.28GiB RSS, but that is not the real store-open cost: the
first Bolt statement triggered lazy graph materialization, took 27.058s, and
raised RSS to 32.93GiB. RSS after the warm-up scan was 32.93GiB; steady state
before shutdown was 33.03GiB. Shutdown was clean. Port-open latency alone
would therefore be a misleading capacity claim.

Differential result: EXACT agreement. Across `results`, `by_benchmark`,
`error_type_results`, and `error_type_by_benchmark`, 293 scalar analytical
cells agreed exactly and 0 differed. Structural comparisons also matched:
241,473 spans, 10,063 trace-level runs, 231,410 relationships (all
FOLLOWED_BY), 0 CHILD_OF edges, 21,388 ERROR spans, 10,063 joined runs, and
label join rate 1.0.

Post-warm-up feature-query latencies were interactive: ERROR spans 0.570s,
immediate same-name adjacency 0.794s, error adjacency 0.086s, span counts
0.227s, chain edges 0.334s, hierarchy edges 0.032s, typed errors 0.072s, and
conversation-id extraction 0.935s. The extraction uses
`substring(attrs, 28, 8)` because canonical attrs JSON starts with
`gen_ai.conversation.id`; it is correct here but brittle as a schema contract.

Three unplanned questions were answered live in Cypher:

- terminal state: runs ending in ERROR fail 41.82% versus 44.06% for runs
  ending OK (-2.23 percentage points). Terminal ERROR is not a positive
  failure signal in this corpus. A real third class exists: 978 runs end
  UNSET and fail 24.64%.
- first-error position, among runs with at least one ERROR: first third
  37.93% failure (580 runs), middle third 53.75% (160), final third 44.44%
  (360). No first-error timestamp ties occurred. Position uses `started_ms`
  ordering, the same ordering used to construct FOLLOWED_BY, because the
  corpus carries no usable sequence property.
- names immediately before ERROR spans, fleet-wide: only four distinct names
  exist. Top entries are `chat openai/aws/claude-opus-4-5` (12,627),
  `chat openai/azure/Kimi-K2.5` (3,898), `chat openai/azure/DeepSeek-V3.2`
  (3,882), and `chat openai/gcp/gemini-3-pro-preview` (799). These are model
  invocation names, not tool root causes.

Design feedback is explicit: exact chain-position ordinals are awkward in
Cypher on this store. A bounded variable-length chain-position probe timed
out at 5.012s under a 5s statement timeout; the server answered a ping 1ms
afterwards, so cancellation worked, but path enumeration is not a practical
positional primitive. Window/recursive ordered-chain support, or preserving
a sequence column during ingest, is the right design answer.

One input discrepancy predates the graph test and is recorded as a finding:
the originally committed `exgentic_labels.csv` omitted `session_id` and
`score`, while `run_key` repeats across trials, so the documented
conversation-id join was impossible. The sidecar was repaired from top-level
source session metadata before verification after all 10,056 existing ordered
shared-column rows matched exactly. This repair supplied labels only; every
graph feature came from Cypher against the store.

Verdict: the engine provably reproduces the independently computed analytical
tables exactly and answers useful unplanned cross-run questions interactively
after warm-up. It cannot honestly be called lightweight at this payload
scale: the 9.7GB parquet checkpoint costs roughly 27s and 33GiB RSS to
materialize on this hardware.

## Tier 3 structural-store architecture validation: claim validated, with scope boundaries

The structural-store hypothesis was tested directly. The Exgentic source was
streamed through the same adapter, trace-id deduplication, and referential
closure as the full build. The single transformation was disclosed in advance:
inside canonical `attrs`, every attribute value over 1 KiB was replaced by
`{"rt.externalized": {"sha256": ..., "bytes": ...}}`. No payload blob service
was built; the structural store carries references only because the claim under
test is that structural analytics do not need payload content.

The transformation externalized 492,526 values containing 31,507,161,772
original bytes across 241,362 spans; 265,143 unique payload hashes were seen.
That is only 17.94% of attribute values but 99.60% of attribute-value bytes:
a small population of repeated/cumulative payloads dominates storage.
The payload composition refines the original claim: cumulative
`gen_ai.input.messages` are the largest class (238,640 values, 15.71GB), but
repeated `gen_ai.tool.definitions` are nearly as large (147,121 values,
14.37GB), with `gen_ai.system_instructions` contributing another 1.25GB and
large output messages 0.17GB. Values at or below 1 KiB remain inline, so this
is a thresholded structural store, not a perfectly payload-free store. A full
scan of the written structural CSV confirmed the contract exactly: 492,526
well-formed reference objects, zero malformed references, zero remaining
string values over 1 KiB, maximum final attrs size 3,039 bytes, and zero
nonempty `args`/`result` payload columns in this chat-only corpus.

The preserved byte sizes also let us test the quadratic-storage mechanism
without payload content. Input-message size was reconstructed for all
241,473 spans (238,640 externalized, 2,833 small inline). Across 9,394 runs
with at least three spans, median Pearson correlation between span position
and cumulative input size was 0.9804 (median R² 0.9621); 90.38% had positive
linear slopes, and the median growth was 1,604 bytes per position. For runs
with at least 20 spans the median correlation was 0.9855 and 96.37% had
positive slopes. If size grows as intercept + increment*position, total stored
history is intercept*n + increment*n(n+1)/2: the quadratic mechanism is
directly supported. The honest caveat is that a cross-run finite-sample
log-log fit gives exponent 1.606 (R² 0.713), with benchmark-specific
exponents around 1.47-1.76. That does not refute the mechanism — run-length
range, large initial prompts, truncation/windowing, benchmark mix, and bytes
produced per step confound such a fit — but it does mean this corpus must not
be cited as proving an exact empirical exponent of 2.0.

Shrinkage exceeded the ~30x claim:

- exact recomputed full-payload CSV bytes: 36,325,829,711
- structural CSV bytes: 371,016,356 (**full/structural ratio 97.91x**)
- full store bytes: 10,357,600,720
- structural store bytes: 84,122,197 (**full/structural ratio 123.13x**)
- canonical attrs JSON bytes before/after: 34,719,472,198 / 279,308,625
  (**before/after ratio 124.31x**)

Compression explains why physical ratios must not be confused with logical
payload ratios. Snappy already compresses the full store's `p_attrs` column
from 33.86GB uncompressed to 10.14GB physical because tool definitions and
message prefixes repeat. The structural store's `p_attrs` is 273MB
uncompressed and 64.6MB physical. Thus the physical store ratio (123x) is an
interaction of externalization and compression, not a pure count of removed
payload bytes.

Serve capacity is the decisive operational result. The structural store
materialized in 1.965s versus 27.058s for the full store (**13.77x faster**).
RSS after materialization was 0.83GiB versus 32.93GiB. High-frequency RSS
monitoring recorded a structural peak of 1.03GiB; the full-store maximum
post-query sample was 33.07GiB (**32.01x lower**). Steady state before
shutdown was 0.93GiB versus 33.03GiB (**35.40x lower**). Post-warm-up feature
queries remained interactive and comparable: ERROR spans 0.483s, immediate
same-name adjacency 0.791s, error adjacency 0.081s, span counts 0.229s, chain
edges 0.320s, typed errors 0.066s, conversation-id extraction 0.630s.

Correctness held exactly. Rerunning the verification harness against the
structural store produced **293/293 exact analytical agreements and 0
differences** across `results`, `by_benchmark`, `error_type_results`, and
`error_type_by_benchmark`. Every structural count comparison was exact:
241,473 spans, 10,063 trace-level runs, 231,410 FOLLOWED_BY edges, 0
CHILD_OF edges, 21,388 ERROR spans, 10,063 joined runs, label join rate 1.0.
The supposedly payload-sensitive conversation-id join did **not** differ:
`gen_ai.conversation.id` is only 8 bytes and remains inline as small
correlation metadata. That is a design classification result, not a patched
exception. The cleaner schema remains a first-class `conversation_id`
property; substring extraction from sorted JSON is still brittle.

The same engine limitation reproduced honestly: the bounded variable-length
chain-position probe timed out at 5.008s, while cancellation remained healthy
(post-probe ping 0.001s). This limitation is topological/query-language
feedback, not payload-related.

Build-time memory also has an important correction. The Python conversion
process peaked at 6.40GiB because it must expand source payloads before
externalizing them; structural ingest reduces storage and serving memory, not
the cost of reading already-inflated source telemetry. The first import run
appeared to report 6.87GB peak RSS, but that was a measurement artifact:
Linux `ru_maxrss` is inherited across fork/exec, so a subprocess spawned by
the Python builder inherits the builder's high-water mark. A direct shell
rerun of the same structural import completed in 4.0s with only **79.9MB
peak RSS** and zero rejections. This also means the earlier full-import 5.2GB
figure is an upper-bound artifact, not a clean importer-only measurement.

Linear capacity extrapolation is necessarily approximate because memory
scales with graph objects and in-memory properties while store bytes depend
on compression. Using measured RSS/store amplification and 57.17GiB available
at report time, this machine's first-order ceiling is about 17.9GB of
physical full-payload store (1.73x the current full corpus) versus 4.66GB of
physical structural store (about 55x the current structural corpus). For a
24GB workstation with an assumed 20GiB usable budget, the estimate is 6.27GB
full-payload store (0.60x the current full corpus — so this corpus does not
fit) versus 1.63GB structural store (about 19x the current structural
corpus). In span-equivalents at the current corpus shape, that is roughly
418k spans full-payload versus 13.4M spans structural on this machine, and
145k versus 4.67M on the 24GB workstation. The physical-byte numbers are not
directly comparable across modes because compression differs; corpus
multiples and span-equivalents are the meaningful comparison.

Verdict: **qualified validation**. The operational core of the architecture
claim is validated for this analytical workload: the structural store is more
than 30x smaller physically, serves on modest hardware with roughly 1GiB
rather than 33GiB RSS, and produces identical structural analytical results.
The qualification is scope and asymptotic precision: the test covers the
293-cell structural suite, not arbitrary payload-content forensics (which are
impossible without payloads by design), and it strongly supports the quadratic
accumulation mechanism without establishing an exact empirical exponent of
2.0 across heterogeneous finite sessions.

## What this validation does NOT claim

- No detection-accuracy claims on unlabeled data (medium/large tiers test
  throughput and correctness of ingestion, not detection)
- No claim/constraint motif evaluation anywhere: no public dataset carries
  these concepts; they remain validated only on synthetic fixtures
- CC-BY-NC data is evaluation-only, never redistributed in the repo
