# Operator decisions

## OD-001 — Preserve RelateTrace functionality and close the P0 dependency chain

Date: 2026-12-09

The operator selected the dependency-preserving resolution to the high-severity blueprint finding. Promote R-015 and R-024 to P0 and update every affected priority, roadmap, and cut-line artifact. Do not remove or weaken the claim/constraint ingestion, motifs, demo outcomes, or guardrail to resolve the finding. Rewrite D-015 and blueprint section 19 so every prerequisite of a P0 outcome is protected as P0. Keep genuinely optional P1 work outside the protected chain.

## OD-002 — Observable guardrail block for R-028

Date: 2026-12-09

The Relate MCP query supplies prior-failure evidence; it does not itself enforce policy. The deterministic CLI/demo harness applies the block: it emits an explicit blocked result with the supporting failure evidence and suppresses the repeated tool invocation. Update R-028, T-028, and the relevant blueprint prose so the acceptance test asserts all four demo outcomes: repeated failed action, dropped constraint, unsupported claim, and the observable guardrail block including suppression of the repeated call. An advisory-only message does not satisfy the block.

## OD-003 — Complete roadmap coverage

Date: 2026-12-09

Assign R-009/T-009 and R-036/T-036 to M6. M0 is complete only when the release checksum/SSH-signature gate (T-031) and Apache-2.0 license file (T-035) are present in addition to its existing conditions. Ensure every in-scope requirement and acceptance test appears in the roadmap.

## OD-004 — Externally produced OTLP evidence

Date: 2026-12-09

Prefer an independently instrumented OTLP JSON trace, not output from the synthetic fixture generator, with provenance, generation commands, and independently derived expected mappings and counts. It must not require a paid LLM or live network access for the core demo. Add it beside the labeled synthetic fixture and use it to test the real-format compatibility risk. If a genuine externally produced trace cannot be obtained within this revision, explicitly narrow ingest compatibility claims to the supported fixture contract and record that real-trace compatibility remains untested; do not present the self-confirming fixture as external evidence.

## OD-005 — Low-severity corrections

Date: 2026-12-09

Correct R-011 notes so 150 of 150 acknowledged writes is claimed only for the plain and retry-budget-20 arms, with the retry-budget-5 completion failures reported separately. Correct R-035 to reference D-014 for Apache-2.0. For the indexing choice, remove the incorrect A-006 citation and mark the unindexed access path as an untested product decision beyond the recorded fixture scale; do not imply a measured larger-scale breakpoint.

## OD-006 — Operator waiver for the Bolt driver source finding

Date: 2026-12-09

The operator accepts the high-severity finding about the neo4j Python driver 6.4.1 source row as a documentation tradeoff. The exact installed or changed driver version is not an application-scope decision for this revision. The matching reviewer waiver is recorded in `.pipeline/waivers.json`; this is an operator-accepted finding, not a claim that it was fixed. Do not add a source row, change the driver version, or otherwise alter the stack to address this waived finding during the next revision.

## OD-007 — Scope and resolutions for blueprint iteration 3

Date: 2026-12-09

Resolve the two remaining non-waived findings from reviewer iteration 2; do not broaden scope.

For R-014, define a deterministic per-run sequence: order spans within each run by `started_at` with `span_id` as the tie-breaker, assign contiguous `seq` values, and create `FOLLOWED_BY` from each span to the next span in that same run only. State the handling of missing ordering fields rather than inventing them. Strengthen T-014 to compare exact expected `CHILD_OF` and `FOLLOWED_BY` endpoint pairs and mapped Span properties, not only edge counts.

For R-019, replace the group-wide min/max rule with a sliding-window rule over calls ordered by `started_ms` with `span_id` as the deterministic tie-breaker. A finding requires at least three calls with the same run, tool name, and args hash where the last call's `started_ms` minus the first call's `started_ms` is at most 60000 ms. Return each distinct qualifying window once with its supporting span IDs. Add the positive boundary case at 0, 1, 59, and 61 seconds, which must detect the 0/1/59 triple, and a negative case at 0, 1, and 61 seconds, which must not flag. Update T-019 and the recorded motif evidence accordingly.

## OD-008 — System-design revision: demo isolation

Date: 2026-12-09

Resolve the R-029 high-severity finding. W1 ingest, W2 concurrent writers, and W4 motif evaluation must run against a resettable scratch copy, not the committed store. The committed store is read-only evidence for W5 step 7, W6, and judge inspection. Give the scratch store an explicitly isolated writer namespace and define its reset procedure: create a fresh scratch directory for each demo run, ingest the fixture there, use writer-specific run IDs that cannot collide with fixture run IDs, bind motif queries to the intended run IDs, and remove the scratch directory afterward. T-027 must run three consecutive times with identical findings and no change to the committed store hash or counts. Update W5, W2, J5, the UI output, and traceability consistently.

## OD-009 — System-design revision: guardrail and motif access paths

Date: 2026-12-09

Resolve the R-024 high-severity finding. Add composite reference indexes justified by the exact guardrail and M2 queries: the guardrail key is run_id, tool_name, args_hash, status; the M2 key is run_id, tool_name, args_hash, started_ms. Keep them in the SQLite reference mirror and verify their access paths with query-plan assertions at the largest designed store. Separately document Relate's actual access-path mechanism from a primary source or mark it untested; SQLite indexes must not be presented as Relate indexes. Add a stage-3 T-025 load test at the largest supported store. If Relate cannot provide an equivalent access path, narrow the supported-scale and latency claims to the measured result instead of claiming 163300 spans.

## OD-010 — System-design revision: contract and atomicity corrections

Date: 2026-12-09

Resolve the remaining contract findings without changing R-ids, T-ids, or traceability columns 1 to 5.

1. Require timeout_seconds with the design value 2 in the MCP request schema and example. The harness wraps the whole HTTP call in a monotonic 2-second deadline, with connect and read timeouts bounded by the remaining budget. T-025 must use a non-responsive local endpoint and assert guardrail_unavailable, a bounded return, and zero tool invocations.
2. Preserve file-wide D-021 semantics by preflighting every run_id in the input file and in the store before any write. S3 must show zero writes for preflight refusal. Any later runtime transaction failure is a separate, explicitly reported partial state; do not describe it as a validation refusal.
3. Keep the W2 writer summary as a non-screen CLI contract rather than adding a new screen. Specify per-writer acknowledged, stored, retried, and exhausted counts and map R-011/R-012 ui_screens to an N/A reason that states this. Remove their incorrect S3 mappings.
4. Add release-gate mappings for every P0/P1 acceptance test, explicitly including T-010, T-011, T-012, T-015, T-018 through T-026, T-029, T-032, and T-034. No P0/P1 test may be omitted.
5. Enforce lowercase hexadecimal alphabets, not only lengths, for content_blob.hash and span.args_hash. Add same-length non-hex and uppercase negative cases to the contract tests.
6. Correct traceability so R-029 maps to W5_demo_run and R-020 includes span as well as claim. Reconcile every ui-spec screen-to-requirement summary with section 5 and traceability.csv, including all S2 mappings.
7. Make the demo launch consume RELATE_QUERY_TIMEOUT_SECS and RELATE_SAFE_MODE and pass the documented serve flags. Add a T-024 safe-mode sub-case covering the guardrail read and an ingest write with their expected acceptance or refusal.
8. Relabel missing-path read-only-open behavior as untested unless a primary source is added. Add a stage-3 T-003 check that the open errors and the path is still absent afterward.

## OD-011 — System-design revision: evidence, failure modes, and scope

Date: 2026-12-09

1. Treat reachability of the pinned Relate release as an explicit install prerequisite, not a solved failure mode. Remove retry-as-control language, document that offline installation is unsupported in the MVP, and add an install-availability test with an actionable error. Do not add a binary mirror or new hosting.
2. Mark the engine's response to RAM exhaustion as untested. The runbook must cover both write refusal and abnormal serve termination. Add a bounded stage-3 exhaustion test under a process memory limit; do not exhaust host memory.
3. Keep content_blob as the deliberate global cross-run deduplication exception. Correct the schema and SRD scope statements: run-scoped tables carry run_id; content_blob is global by hash. Access is only through run-scoped READ_BLOB/WROTE_BLOB edges; blobs are retained for the store lifetime and have no independent delete operation in the MVP. Add a cross-run same-hash case proving one blob and separate run-scoped edges.
4. Change the SRD assumptions reference from handoff.meta.json to handoff.json.
5. Expand the S2 guardrail-unavailable microcopy to tell the operator to check serve, RELATE_MCP_URL or its port, and RELATE_AUTH, while retaining fail-closed and tool-not-invoked statements.

## OD-012 — System-design decision-register location

Date: 2026-12-09

Do not append to `1_blueprint/decisions.md` and do not invalidate the locked blueprint. The stage method explicitly forbids that write and designates `design-spec.md` as the stage-2 ADR location. Make the design-spec register the required equivalent: label it as the `[system_design]` decision register and prefix D-020 through D-033 with `[system_design]`, retaining their sources, alternatives, reversal triggers, and costs. Record this resolution in the revision log.

## OD-013 — Implementation iteration 6: release-blocking resolutions

Date: 2026-12-10

Resolve the four high-severity findings from reviewer iteration 5 without adding new product behavior.

1. M6.6 and its public-clone test must receive `RELATETRACE_CLONE_URL` from M6.5. Put the export in every acceptance, build, and verification command that clones or runs the demo. `tests/test_demo_clone.py` reads that variable, requires an HTTPS URL, clones into a fresh temporary directory, and runs the demo there. No local-path clone is allowed. Keep the complete `RELATETRACE_CLONE_URL`, `RELATETRACE_REPO`, and `VIDEO_PATH` contract in M6.9.
2. Create parent directories before the literal commands that need them: `mkdir -p distribution` before the M0.3 download and `mkdir -p docs` before the M1.8 copy. Update numbered instructions, Agent prompts, and verification evidence consistently.
3. M4.3 has exactly three statuses: `guardrail_unavailable`, `blocked`, and `allowed`. Replace every "four statuses" statement and checklist item with three. An unknown request key is a CLI argument-validation error with a non-zero exit, no MCP call, and no tool invocation; it is not a fourth guardrail status. Test that rejection without adding a new verdict.
4. Give the 16330-span latency measurement its own top-level outcome file, `results/scale_p95.json`, using the standard outcome keys for `T-025-p95`. Keep the complete measurements in `results/scale.json`, but do not nest the gate outcome there. M5.8 writes both files. The release gate runs `gate_state.py` separately on `results/guardrail_latency.json` and `results/scale_p95.json`, then combines the two T-025-p95 states with the explicit precedence FAIL over NARROWED over PASS. Add a test for that combination and update M6.9 and milestones.md section 4.

## OD-014 — Implementation iteration 6: remaining corrections

Date: 2026-12-10

Resolve the ten medium/low findings from reviewer iteration 5.

1. M0.1 Agent prompt must use `git init -b main`, matching its build instruction and toolchain evidence.
2. M0.1 creates the repository `.env.example` from the approved stage-2 template, including `RELATE_SAFE_MODE=0` and the required non-secret keys and placeholders. M4.4 verifies that file and the default. When `RELATE_SAFE_MODE` is unset, `scripts/serve.sh` maps it to safe mode off (`--no-safe`); only the value 1 maps to `--safe`.
3. Change the M4 milestone header to 250 minutes to match its steps and the milestone table. Do not change the 2080-minute total.
4. In milestones.md section 4, describe `results/guardrail_latency.json` as the 22-span fixture measurement from M4.5. The 16330-span measurement belongs only to M5.8 and `results/scale_p95.json`.
5. Limit riskiest assumption S3 to the planned 1633-span and 16330-span measurements. Mark 163300 spans and 100x RAM as untested and outside the claimed scope in context.md, M5.10, and the scale documentation checks.
6. Regenerate R-009 traceability and `plan/coverage.csv` from the plan's actual graph-touching files. Include `scripts/scale_store.py` at minimum and every other script the M6.4 scan finds invoking graph reads or writes; document any exclusion. Do not alter traceability columns 1 to 10.
7. Remove the unsupported sidecar and telemetry "measured" claims. Sidecar names are UNTESTED until M5.2 observes and records them. `DO_NOT_TRACK=1` is a configuration requirement: cite the existing primary Relate telemetry source if it supports the behavior; otherwise test only that the demo exports the variable and make no telemetry-effect claim.
8. M6.9 must run `tests/test_scale_claims.py` after all T-025 measurements are regenerated and before the claim-scope check and tag. The tag remains blocked if the scale figures differ from the result files.
9. M4.7 definition of done accepts `PASS`, `NARROWED` with its `decision_ref`, or the initially allowed `FAIL` state for T-024-safe under the existing transition.
10. M5.5 must capture its own fresh diagnostic `strace` in its scratch directory and remove it afterward. Do not refer to the later M5.7 trace file.

## OD-015 — Implementation iteration 7: cold-execution resolutions

Date: 2026-12-10

Resolve the four high-severity and three medium findings from reviewer iteration 6.

1. Probe and record the exact recursive directory-removal form `rm -rf -- <dir>` in the toolchain. M5.3, M5.5, and M6.5 must use a quoted `rm -rf -- "$scratch_dir"` in their EXIT traps, removing only the directory created by that step. Verify that a non-empty scratch directory is removed and that no other path is touched.
2. Aggregate the two T-025-p95 states and the T-025-d state into the single T-025 gate row with precedence FAIL over NARROWED over PASS. A valid p95 pass plus a valid exhaustion measurement that is NARROWED produces overall NARROWED. Any invalid measurement produces FAIL. All targets met produces PASS. Add release-gate tests for all-pass, p95 pass plus exhaustion NARROWED, and T-025-d FAIL, and implement the rule in `scripts/release_gate.sh`.
3. M3.3 writes and verifies `results/plain_arm.json` with acknowledged, stored, retried, and exhausted counts per writer and in total. Commit that repository measurement artifact; do not commit stage evidence and do not create an empty commit.
4. Define the exact guardrail CLI command `python -m relatetrace guardrail --request-file <path>` in `relatetrace/cli.py`. It accepts only the documented request keys. An unknown key exits non-zero, writes an argument-validation error, performs no MCP call, and invokes no tool. Add `relatetrace/cli.py` and a subprocess test to M4.3. Keep the three statuses unchanged.
5. M0.3 runs `mkdir -p "$RELATE_BIN_DIR"` immediately before `install -m 0755`. The live-install test must use a destination directory whose parent does not initially exist.
6. Add `SHOW CONSTRAINTS` to the M1.3 pending probe table and toolchain, and run that probe before using it in the diagnostic branch. If the statement is unsupported, use the already measured read-only constraint check instead; do not leave an unprobed dependency in the failure path.
7. Extend `compile_plan.py` path recognition to include `.env.example`. Regenerate `plan/coverage.csv` and traceability columns 11 to 14, and add a compile-guard assertion that M0.1 creates `.env.example` before M4.4 uses it. Do not alter traceability columns 1 to 10.

## OD-016 — Implementation iteration 8: executable release evidence

Date: 2026-12-10

Resolve the one high, seven medium, and one low finding from reviewer iteration 7.

1. Separate fresh release measurements from committed claim evidence. Measurement tests accept `RELATETRACE_RESULTS_DIR`, defaulting to `results`. M6.9 first runs `tests/test_scale_claims.py` against the committed results and documentation. It then creates a temporary results directory with a trapped `rm -rf --` cleanup, reruns the measurement tests into that directory, and classifies those fresh outcomes. The gate must not overwrite committed result files or run the documentation-equality check against temporary measurements. Add a test that a gate run leaves the committed result files and git tree unchanged. Update M5.10, M6.9, and milestones.md section 4 consistently.
2. M0.1 creates and commits the required directory skeleton: `scripts`, `fixtures`, `relatetrace`, `tests`, `results`, and `store`. Use `.gitkeep` where a directory has no committed file yet. Later steps may also create parents defensively, but M0.1 is the clean-checkout guarantee. Extend `compile_plan.py` with a parent-directory guard that fails if any required directory is absent from the M0.1 creation list.
3. State the installer URL contract exactly. The default `RELATE_RELEASE_BASE` is `https://github.com/relatedb/relate/releases/download`, and the script appends `/v1.6.0/` before `relate-linux-amd64`, `SHA256SUMS`, and `SHA256SUMS.sig`. A test override uses the same `/v1.6.0/` suffix under its supplied base. Probe and record all three default URLs in toolchain.md. Keep the pinned key URL separate and unchanged.
4. Installer failure sub-cases (a), (b), and (c) use an isolated `RELATE_BIN_DIR`. For a destination that does not exist, assert that neither the directory nor the binary is created on failure. For a destination containing a sentinel file, assert that the sentinel and any existing binary remain byte-for-byte unchanged. The install directory may change only after every check passes.
5. Installer downloads and both clone operations use trapped scratch directories created on the same line as `mktemp -d` and removed with `rm -rf --`. M0.3 downloads outside the repository. M0.6 and M6.9 use the same cleanup rule for clones. M0.1 ignores release assets, manifests, `.venv`, `__pycache__`, and test caches; M0.6 replaces `git add -A` with explicit paths and asserts that no release asset, manifest, cache, or scratch file is committed.
6. M0.6 probes the exact SkeletonMarker CREATE before its acceptance test and records the result in toolchain.md section 7. M5.9 probes the exact `prlimit --as=<bytes> -- relate serve` invocation before its acceptance test and records that result too. Neither acceptance path may rely on a form still marked PENDING.
7. M1.11 must probe the complete WINDOW_QUERY PROFILE invocation with every required repeated `--param` flag and concrete fixture values, record the full command and output in toolchain.md, and pass the same recorded form to M5.8. If repeated `--param` is unsupported, stop and escalate rather than inventing a binding form.
8. Make OD-based narrowing executable and persistent. Vendor `operator_decisions.md` into the product repository at M0.1 and refresh it in M6.8 before the gate. `gate_state.py` resolves it from the repository root by default and accepts an explicit `--decisions` path. M4.4 and M5.2 read `RELATETRACE_SAFE_MODE_DECISION_REF` and `RELATETRACE_STORE_HASH_DECISION_REF` respectively and write the referenced OD id into their outcome files; M6.9 passes those variables through to fresh measurement runs. Add tests proving that T-024-safe and T-027 move from FAIL to NARROWED only when the referenced OD exists, and that a release rerun does not erase the reference.
9. Update `plan/context.md` input line and decision table to include OD-013 through OD-016 and the step locations they govern. The revision log must map these decisions to the new steps and guards.

## OD-017 — Implementation iteration 10: gate lifetime, query identity, and evidence

Date: 2026-12-10

Resolve the four high, four medium, and two low findings from reviewer iteration 9.

1. Keep the fresh results directory alive until classification and the committed-tree check finish. Create it in the top-level gate shell with one EXIT trap; measurements, `gate_state.py`, and the tree check all run before that shell exits. Do not classify files in a later subshell or after cleanup. Add a test that the fresh outcomes exist and are read successfully before the trap runs.
2. Define one canonical `WINDOW_QUERY` with parameters `$run`, `$window_ms`, and `$repeats` in a shared query module. M2.4 imports that exact statement, M1.11 probes it, and M5.8 profiles it. No step may keep a two-parameter variant. Add a compile or test assertion that the statement text and parameter names agree.
3. Record scale-store-specific bindings. For each generated store, select an existing generated run ID and save it with the PROFILE output. For the guardrail PROFILE, select an actual failed span in that store and bind its run ID, tool name, and args hash. Assert the run exists and the PROFILE touches rows; save the bindings, row counts, and plans. M5.8 must not reuse a fixture run ID on a store that does not contain it.
4. Check only the downloaded asset against the multi-asset manifest with `grep -F '  relate-linux-amd64' SHA256SUMS | sha256sum -c -`. Record that exact command in toolchain.md. Add a multi-asset manifest test containing undownloaded decoy assets and prove that only the selected asset is checked.
5. `scripts/demo.sh` writes `${RELATETRACE_RESULTS_DIR:-results}/demo.json`. Gate runs point that variable at the fresh temporary results directory, so M5.4, M5.6, and the demo gate rows cannot dirty committed results. Add a gate test that three demo runs leave committed files byte-identical.
6. This submission uses a video only, matching the hackathon requirement. Remove the no-login demo-link alternative from M6.7 and state that `VIDEO_PATH` is the single M6.9 demo artifact. Do not add a `DEMO_LINK_URL` branch.
7. M5.9 uses `${RELATE_EXHAUST_AS_BYTES:-2147483648}` in the manual probe, exports the selected value for the acceptance test, and records the exact expanded command in toolchain.md.
8. Create a hashed stage-owned source snapshot at `3_implementation/plan/operator_decisions.md` containing OD-001 through OD-017. M0.1 and M6.8 copy that snapshot into the product repository, and `gate_state.py` reads the vendored file. Keep the challenge-root register authoritative for future revisions, but do not leave the cold-clone path dependent on an untracked file.
9. M0.1 verification names five `.gitkeep` files and uses `git status --short --untracked-files=all` so each path is visible. M6.3 says six remaining README sections and enumerates Setup, Demo, Telemetry, AI tool use, Third-party tools, and Limitations.
10. Update `plan/context.md` and the revision log to include OD-017 and the step locations it governs.

## OD-018 — Time-permitting post-MVP stretch work

Date: 2026-12-10

The P0/P1 MVP scope and release gates are unchanged. R-037 (browser explorer) and R-038 (vector search) remain outside the committed MVP. If the M6 release gate is complete and time remains before the submission deadline, the operator may implement the browser explorer, vector search, or both as clearly documented post-MVP stretch work. They must not delay or weaken any P0/P1 release gate; if either is incomplete or destabilizes the MVP, omit it and preserve the passing core submission.
