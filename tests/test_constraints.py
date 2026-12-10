import os

import pytest

from relatetrace.store import driver, init_schema


def count_spans(session):
    return session.run("MATCH (s:Span) RETURN count(s) AS n").single()["n"]


def test_duplicate_span_key_and_seq_are_refused_over_bolt(relate_server, capsys):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    bolt_driver = driver()
    try:
        init_schema(bolt_driver)
        with bolt_driver.session() as session:
            session.run(
                "CREATE (:Span {run_id: 'r', span_id: 's1', seq: 0})"
            ).consume()
            key_error = None
            try:
                session.run(
                    "CREATE (:Span {run_id: 'r', span_id: 's1', seq: 1})"
                ).consume()
            except Exception as exc:  # noqa: BLE001 - test records the driver class
                key_error = exc
            assert key_error is not None
            assert count_spans(session) == 1

            seq_error = None
            try:
                session.run(
                    "CREATE (:Span {run_id: 'r', span_id: 's2', seq: 0})"
                ).consume()
            except Exception as exc:  # noqa: BLE001 - test records the driver class
                seq_error = exc
            assert seq_error is not None
            assert count_spans(session) == 1
    finally:
        bolt_driver.close()
    print(f"key_error_class={type(key_error).__name__}")
    print(f"seq_error_class={type(seq_error).__name__}")
    captured = capsys.readouterr()
    assert "key_error_class=" in captured.out
    assert "seq_error_class=" in captured.out
