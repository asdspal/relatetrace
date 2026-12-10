"""Concurrent writer clients with a bounded retry budget (D-004, J2)."""
from __future__ import annotations

import random
import subprocess
import sys
import threading
import time

from .store import driver as env_driver

HOT_INCREMENT = (
    "MERGE (c:Counter {id: 'hot'}) "
    "ON CREATE SET c.n = 0 "
    "SET c.n = c.n + 1"
)
SPAN_WRITE = (
    "CREATE (:Span {run_id: $run_id, span_id: $span_id, seq: $seq, "
    "writer: $writer, status: 'OK', kind: 'tool'})"
)


def lock_probe(path):
    """Attempt a second writable open of a store in a child process.

    Returns the child output text: the refusal error, or a success marker.
    """
    child = (
        "import sys, relate\n"
        "try:\n"
        "    conn = relate.connect(sys.argv[1])\n"
        "    conn.execute(\"CREATE (:Run {run_id: 'lock-probe-second'})\")\n"
        "    print('SECOND WRITER SUCCEEDED')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", child, str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return (proc.stdout.strip() or proc.stderr.strip())[:400]


def _is_conflict(exc):
    return "conflict" in str(exc).lower()


def write_transaction_with_retry(work, budget):
    """Run work() once plus up to budget retries on write-write conflicts.

    work() performs one full transaction attempt and raises on failure.
    Returns acknowledged/attempts/retried/exhausted counts.
    """
    attempts = 0
    for try_no in range(budget + 1):
        attempts += 1
        try:
            work()
        except Exception as exc:  # noqa: BLE001 - classified by message below
            if _is_conflict(exc) and try_no < budget:
                time.sleep(random.uniform(0, 0.005) * (try_no + 1))
                continue
            return {
                "acknowledged": False,
                "attempts": attempts,
                "retried": attempts - 1,
                "exhausted": _is_conflict(exc),
            }
        else:
            return {
                "acknowledged": True,
                "attempts": attempts,
                "retried": attempts - 1,
                "exhausted": False,
            }
    return {"acknowledged": False, "attempts": attempts, "retried": attempts - 1, "exhausted": True}


def _write_one_span(session, run_id, span_id, seq, writer, hot):
    tx = session.begin_transaction()
    try:
        tx.run(
            SPAN_WRITE,
            run_id=run_id,
            span_id=span_id,
            seq=seq,
            writer=writer,
        ).consume()
        if hot:
            tx.run(HOT_INCREMENT).consume()
        tx.commit()
    except BaseException:
        try:
            tx.close()
        finally:
            pass
        raise


def _writer_thread(uri_env_driver_factory, name, run_id, txs, budget, hot, out, index):
    thread_driver = uri_env_driver_factory()
    acknowledged = retried = 0
    exhausted_list = []
    span_ids = []
    try:
        with thread_driver.session() as session:
            for i in range(txs):
                span_id = f"{run_id}-{i}"

                def work(span_id=span_id, index=i):
                    _write_one_span(session, run_id, span_id, index, name, hot)

                outcome = write_transaction_with_retry(work, budget)
                retried += outcome["retried"]
                if outcome["acknowledged"]:
                    acknowledged += 1
                    span_ids.append(span_id)
                else:
                    exhausted_list.append({"writer": name, "run_id": run_id, "index": i})
    finally:
        thread_driver.close()
    out[index] = {
        "writer": name,
        "run_id": run_id,
        "acknowledged": acknowledged,
        "retried": retried,
        "exhausted": len(exhausted_list),
        "exhausted_list": exhausted_list,
        "span_ids": span_ids,
    }


def write_arm(driver, writers, txs, budget, hot, nonce):
    """Run `writers` threads, each writing `txs` one-span transactions.

    Run IDs are wr-w<n>-<nonce>; span IDs are unique per transaction.
    Returns per-writer and total counts, with stored counts verified
    against the store through `driver`.
    """
    out = [None] * writers
    threads = []
    for index in range(writers):
        name = f"w{index + 1}"
        run_id = f"wr-{name}-{nonce}"
        thread = threading.Thread(
            target=_writer_thread,
            args=(env_driver, name, run_id, txs, budget, hot, out, index),
        )
        threads.append(thread)
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=300)
    rows = []
    for row in out:
        with driver.session() as session:
            stored = session.run(
                "MATCH (s:Span {run_id: $run_id}) RETURN count(s) AS n",
                run_id=row["run_id"],
            ).single()["n"]
        row["stored"] = stored
        rows.append(row)
    total = {
        key: sum(row[key] for row in rows)
        for key in ("acknowledged", "stored", "retried", "exhausted")
    }
    return {"nonce": nonce, "hot": hot, "budget": budget, "writers": rows, "total": total}


def print_writer_summary(arm, out=print):
    """W2 writer summary, ui-spec section 5.4."""
    out(f"{'writer':7} {'run_id':22} {'acknowledged':12} {'stored':7} {'retried':8} exhausted")
    for row in arm["writers"]:
        out(
            f"{row['writer']:7} {row['run_id']:22} {row['acknowledged']:<12} "
            f"{row['stored']:<7} {row['retried']:<8} {row['exhausted']}"
        )
    total = arm["total"]
    out(
        f"{'total':7} {'':22} {total['acknowledged']:<12} "
        f"{total['stored']:<7} {total['retried']:<8} {total['exhausted']}"
    )
    mismatched = [row["writer"] for row in arm["writers"] if row["stored"] != row["acknowledged"]]
    if mismatched:
        out(f"integrity: stored differs from acknowledged for {', '.join(mismatched)}. Exit 1.")
        return 1
    for row in arm["writers"]:
        for entry in row["exhausted_list"]:
            out(
                f"exhausted: writer {entry['writer']} run {entry['run_id']} "
                f"transaction {entry['index']}"
            )
    if total["exhausted"]:
        out("integrity: stored equals acknowledged for each writer. Exit 1.")
        return 1
    out("integrity: stored equals acknowledged for each writer. Exit 0.")
    return 0


def arm_integrity(arm):
    """stored equals acknowledged for each writer."""
    return all(row["stored"] == row["acknowledged"] for row in arm["writers"])


def arm_completion(arm, writers, txs):
    """every planned transaction was acknowledged."""
    return arm["total"]["acknowledged"] == writers * txs


def write_evidence(driver, path, writers=3, txs=50):
    """Run the three arms and write the concurrency evidence JSON."""
    import json
    import secrets

    arms = {}
    for label, budget, hot in (
        ("plain", 20, False),
        ("hot_budget_5", 5, True),
        ("hot_budget_20", 20, True),
    ):
        nonce = secrets.token_hex(4)
        arm = write_arm(driver, writers=writers, txs=txs, budget=budget, hot=hot, nonce=nonce)
        arms[label] = {
            "acknowledged": arm["total"]["acknowledged"],
            "stored": arm["total"]["stored"],
            "retried": arm["total"]["retried"],
            "exhausted": arm["total"]["exhausted"],
            "integrity": arm_integrity(arm),
            "completion": arm_completion(arm, writers, txs),
            "nonce": nonce,
            "budget": budget,
            "hot": hot,
        }
    payload = {"arms": arms, "claim_scope": ["plain", "hot_budget_20"]}
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, sort_keys=True) + "\n")
    return payload
