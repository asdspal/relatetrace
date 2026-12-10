#!/usr/bin/env python3
"""Release-gate row table and T-025 combination (milestones.md section 4).

Importable so tests can verify the 36-row order and the combination rules
without running the gate. `release_gate.sh` drives the phases and calls
`row_command` for each row.
"""
from __future__ import annotations

# The 36 P0/P1 acceptance tests in milestones.md section 4 order, each mapped
# to the pytest files that prove it. Outcome-file rows are decided by
# gate_state.py instead of the pytest exit code alone.
ROWS = [
    ("T-001", ["tests/test_github_topic.py"], None),
    ("T-002", ["tests/test_cold_clone.py"], None),
    ("T-003", ["tests/test_store_reopen.py"], None),
    ("T-004", ["tests/test_demo_clone.py"], None),
    ("T-005", ["tests/test_video.py"], None),
    ("T-006", ["tests/test_readme_claims.py"], None),
    ("T-007", ["tests/test_dates.py"], None),
    ("T-008", ["tests/test_readme_headings.py"], None),
    ("T-009", ["tests/test_relate_only.py"], None),
    ("T-010", ["tests/test_lock_and_auth.py"], None),
    ("T-011", ["tests/test_writers_plain.py", "tests/test_plain_arm_artifact.py"], None),
    ("T-012", ["tests/test_writers_hot.py"], None),
    ("T-013", ["tests/test_otlp_parse.py"], None),
    ("T-014", ["tests/test_ingest_edges.py", "tests/test_oracle_pairs.py"], None),
    ("T-015", ["tests/test_ingest_claims.py"], None),
    ("T-016", ["tests/test_content_blob.py"], None),
    ("T-017", ["tests/test_ingest_cli.py"], None),
    ("T-018", ["tests/test_motifs_m134.py"], None),
    ("T-019", ["tests/test_m2_window.py"], None),
    ("T-020", ["tests/test_motifs_m134.py"], None),
    ("T-021", ["tests/test_motifs_m134.py"], None),
    ("T-022", ["tests/test_confusion.py"], None),
    ("T-023", ["tests/test_determinism.py"], None),
    ("T-024", ["tests/test_guardrail_policy.py", "tests/test_guardrail_unavailable.py",
               "tests/test_guardrail_statement.py"], "safe_mode.json"),
    ("T-025", ["tests/test_guardrail_statement.py"], "T-025-combined"),
    ("T-026", ["tests/test_cli_output.py"], None),
    ("T-027", ["tests/test_store_hash.py"], "store_hash.json"),
    ("T-028", ["tests/test_demo_outcomes.py"], None),
    ("T-029", ["tests/test_demo_tail.py"], None),
    ("T-030", ["tests/test_offline_demo.py"], None),
    ("T-031", ["tests/test_install_relate.py"], None),
    ("T-032", ["tests/test_readme_claims.py"], None),
    ("T-033", ["tests/test_count_parity.py"], None),
    ("T-034", ["tests/test_readme_motif_table.py"], None),
    ("T-035", ["tests/test_repo_files.py"], None),
    ("T-036", ["tests/test_cold_clone.py"], "cold_clone.json"),
]

ROW_ORDER = [row[0] for row in ROWS]

T025_FILES = {
    "guardrail_latency": "guardrail_latency.json",
    "scale_p95": "scale_p95.json",
    "exhaustion": "exhaustion.json",
}

# Rows whose transition table entry allows a NARROWED state at the release
# gate. Everything else must be PASS.
NARROWED_ALLOWED = {"T-025", "T-036"}


def combine_t025(states):
    """Combine the three T-025 sub-states: FAIL over NARROWED over PASS."""
    if "FAIL" in states:
        return "FAIL"
    if "NARROWED" in states:
        return "NARROWED"
    return "PASS"


def main():
    for row_id, files, outcome in ROWS:
        print(f"{row_id}: {' '.join(files)}" + (f" [outcome {outcome}]" if outcome else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
