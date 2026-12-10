"""Exhaustion: a transaction failing on every attempt stops at budget plus one."""
from __future__ import annotations

from relatetrace.writers import write_transaction_with_retry


def always_conflict():
    raise RuntimeError("simulated write-write conflict on commit")


def test_exhausted_after_budget_plus_one_attempts():
    calls = []

    def work():
        calls.append(1)
        always_conflict()

    outcome = write_transaction_with_retry(work, budget=5)
    print(f"outcome={outcome} attempts={len(calls)}")
    assert len(calls) == 6  # budget 5 plus the first attempt
    assert outcome["attempts"] == 6
    assert outcome["acknowledged"] is False
    assert outcome["exhausted"] is True
    # an exhausted transaction is never counted as stored
    assert outcome.get("stored", 0) == 0


def test_non_conflict_error_is_not_retried():
    calls = []

    def work():
        calls.append(1)
        raise ValueError("some non-transient failure")

    outcome = write_transaction_with_retry(work, budget=5)
    assert len(calls) == 1
    assert outcome["acknowledged"] is False


def test_eventual_success_is_acknowledged():
    calls = []

    def work():
        calls.append(1)
        if len(calls) < 3:
            always_conflict()

    outcome = write_transaction_with_retry(work, budget=5)
    assert outcome["acknowledged"] is True
    assert outcome["exhausted"] is False
    assert outcome["attempts"] == 3
    assert outcome["retried"] == 2
