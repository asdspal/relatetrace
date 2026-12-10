# RelateTrace runbook

Top failure modes and what to do. Entries follow srd.md section 13; the two RAM
outcomes are recorded, not asserted, because the engine's response to memory
pressure is measured by `tests/test_exhaustion.py` and written to
`results/exhaustion.json`.

## serve not running

Start serve, then rerun the step. The guardrail writes `guardrail_unavailable`
until then. No tool invocation is ever made without an answer.

## storage locked

A second writer is running. Stop it. Read-only opens still work beside the
writer, so inspection does not have to wait.

## guardrail_unavailable

Check serve, the port, and `RELATE_AUTH`. Calls are never made without an
answer; treat this status as a signal about the infrastructure, not the span.

## exhausted transaction

After the writers finish, ingest a file that holds the named run. The run was
not written, so the rerun is safe (D-021, W1). The writers table names every
exhausted transaction.

## write refusal under memory pressure

A refused write is reported, not retried. Check the serve exit status and its
error output. Confirm the store with the read-only count, then ingest the runs
listed as not written. The logical size cap that refuses growing writes is
unset by default, so a refusal means the engine itself declined the write.

## abnormal termination of serve under memory pressure

If serve stopped, restart it, confirm the store with the read-only count, and
ingest the runs listed as not written. The engine's response is recorded in
`results/exhaustion.json` (`write_refused`, `serve_terminated`, `completed`,
or `timeout`); the outcome is information for the operator, not a pass/fail
gate.

## checksum mismatch on the binary

Stop. Download again, and compare with the signed sums.
