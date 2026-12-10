import os

from relatetrace.ingest import ingest_file
from relatetrace.store import driver

FIXTURE = "fixtures/synthetic_runs.otlp.json"


def connect(relate_server):
    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    return driver()


def scalar(session, query):
    return session.run(query).single()["n"]


def test_claims_constraints_and_edges_are_written(relate_server):
    bolt_driver = connect(relate_server)
    try:
        ingest_file(FIXTURE, bolt_driver)
        with bolt_driver.session() as session:
            claims = scalar(session, "MATCH (c:Claim) RETURN count(c) AS n")
            constraints = scalar(session, "MATCH (k:Constraint) RETURN count(k) AS n")
            carries = scalar(
                session,
                "MATCH (s:Span)-[r:CARRIES_CONSTRAINT]->(k:Constraint) "
                "WHERE s.run_id = k.run_id RETURN count(r) AS n",
            )
            emitted = scalar(session, "MATCH (:Claim)-[r:EMITTED_BY]->(:Span) RETURN count(r) AS n")
            rows = list(session.run("MATCH (c:Claim) RETURN c.verified AS verified"))
        assert claims == 2
        assert constraints == 2
        assert carries == 3
        assert emitted == 2
        assert sorted(row["verified"] for row in rows) == [False, True]
        print(f"claims={claims} constraints={constraints} carries={carries}")
    finally:
        bolt_driver.close()
