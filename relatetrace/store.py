"""Relate Bolt driver helpers and schema bootstrap."""
from __future__ import annotations

import os

from neo4j import GraphDatabase

SPAN_KEY_DDL = (
    "CREATE CONSTRAINT span_key IF NOT EXISTS FOR (s:Span) "
    "REQUIRE (s.run_id, s.span_id) IS NODE KEY"
)
SPAN_SEQ_DDL = (
    "CREATE CONSTRAINT span_seq IF NOT EXISTS FOR (s:Span) "
    "REQUIRE (s.run_id, s.seq) IS UNIQUE"
)

CLAIM_KEY_DDL = (
    "CREATE CONSTRAINT claim_key IF NOT EXISTS FOR (c:Claim) "
    "REQUIRE (c.run_id, c.claim_id) IS NODE KEY"
)
BLOB_KEY_DDL = (
    "CREATE CONSTRAINT blob_key IF NOT EXISTS FOR (b:ContentBlob) "
    "REQUIRE (b.hash) IS NODE KEY"
)
CONSTRAINT_KEY_DDL = (
    "CREATE CONSTRAINT constraint_key IF NOT EXISTS FOR (k:Constraint) "
    "REQUIRE (k.run_id, k.id) IS NODE KEY"
)


def driver():
    url = os.environ.get("RELATE_BOLT_URL", "bolt://127.0.0.1:7687")
    auth_value = os.environ.get("RELATE_AUTH")
    if not auth_value:
        raise RuntimeError("RELATE_AUTH is not set")
    user, password = auth_value.split(":", 1)
    return GraphDatabase.driver(
        url,
        auth=(user, password),
        connection_timeout=2.0,
        connection_acquisition_timeout=2.0,
    )


def init_schema(bolt_driver):
    with bolt_driver.session() as session:
        session.run(SPAN_KEY_DDL).consume()
        session.run(SPAN_SEQ_DDL).consume()
        session.run(CLAIM_KEY_DDL).consume()
        session.run(CONSTRAINT_KEY_DDL).consume()
        session.run(BLOB_KEY_DDL).consume()



def existing_run_ids(bolt_driver, run_ids):
    with bolt_driver.session() as session:
        result = session.run(
            "MATCH (r:Run) WHERE r.run_id IN $run_ids RETURN r.run_id AS run_id",
            run_ids=list(run_ids),
        )
        return {row["run_id"] for row in result}


def open_read_only(path):
    """Open a directory store read-only through the relate binding (D-002).

    A missing path is an error and is never created.
    """
    import relate

    return relate.connect(str(path), read_only=True)
