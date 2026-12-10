"""T-009: graph access only through relate/neo4j; quoted values are data."""
from __future__ import annotations

import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ["relatetrace", "scripts", "tests"]
FORBIDDEN = {"py2neo", "networkx", "igraph", "pyarango", "gremlinpython", "falkordb", "kuzu"}
ALLOWED_GRAPH_CLIENTS = {"relate", "neo4j"}
GRAPHY_HINTS = {"neo4j", "relate", "py2neo", "networkx", "igraph", "pyarango", "gremlinpython", "falkordb", "kuzu"}


def iter_python_files():
    for directory in SCAN_DIRS:
        yield from sorted((ROOT / directory).rglob("*.py"))


def test_no_forbidden_graph_imports():
    imports = {}
    for path in iter_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.setdefault(alias.name.split(".")[0], set()).add(str(path.relative_to(ROOT)))
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.setdefault(node.module.split(".")[0], set()).add(str(path.relative_to(ROOT)))
    graph_imports = {name: files for name, files in imports.items() if name in GRAPHY_HINTS}
    print(f"graph-ish imports: {sorted(graph_imports)}")
    forbidden_found = {name: files for name, files in graph_imports.items() if name in FORBIDDEN}
    assert not forbidden_found, f"forbidden graph clients imported: {forbidden_found}"
    unexpected = set(graph_imports) - ALLOWED_GRAPH_CLIENTS
    assert not unexpected, f"unexpected graph clients: {unexpected}"
    assert "relate" in graph_imports and "neo4j" in graph_imports


def test_neo4j_driver_only_against_configured_bolt_url():
    """neo4j.GraphDatabase.driver must be fed the Relate Bolt URL from configuration."""
    source = (ROOT / "relatetrace" / "store.py").read_text(encoding="utf-8")
    assert "GraphDatabase.driver" in source
    assert "RELATE_BOLT_URL" in source, "driver not bound to the configured Relate Bolt URL"


def test_quoted_value_injection_round_trip(relate_server):
    hostile = "x'); MATCH (n) DETACH DELETE n //"
    import os

    from relatetrace.store import driver

    os.environ["RELATE_BOLT_URL"] = f"bolt://127.0.0.1:{relate_server.bolt_port}"
    os.environ["RELATE_AUTH"] = relate_server.auth
    bolt = driver()
    try:
        with bolt.session() as session:
            session.run(
                "CREATE (n:InjectionProbe {run_id: $run, payload: $payload})",
                run="injection-probe", payload=hostile,
            ).consume()
            read_back = session.run(
                "MATCH (n:InjectionProbe {run_id: $run}) RETURN n.payload AS payload",
                run="injection-probe",
            ).single()["payload"]
            count_before = session.run("MATCH (n) RETURN count(n) AS n").single()["n"]
            session.run(
                "MATCH (n:InjectionProbe) DETACH DELETE n"
            ).consume()
            count_after = count_before - 1
            final = session.run("MATCH (n) RETURN count(n) AS n").single()["n"]
        assert read_back == hostile, f"hostile value mutated: {read_back!r}"
        assert final == count_after, "node count inconsistent after cleanup"
    finally:
        bolt.close()
    relate_server.stop()


def test_no_string_built_cypher():
    offenders = []
    pattern = subprocess.run(
        ["grep", "-rn", "-E", "MATCH|CREATE|MERGE|RETURN", *SCAN_DIRS],
        capture_output=True, text=True, cwd=ROOT, check=False,
    )
    for line in pattern.stdout.splitlines():
        if ".pyc" in line:
            continue
        code = line.split(":", 2)[-1]
        import re as re_module

        fstring = re_module.search(r'(?<![A-Za-z0-9_])f"', code) or re_module.search(
            r"(?<![A-Za-z0-9_])f'", code
        )
        percent_format = re_module.search(r"%[sd]", code)
        if fstring or percent_format:
            offenders.append(line[:160])
    print(f"string-built cypher offenders: {offenders}")
    assert not offenders, f"string-built Cypher found: {offenders}"
