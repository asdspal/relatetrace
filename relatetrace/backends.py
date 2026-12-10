"""Query-runner adapters over the Bolt driver and the embedded relate binding."""
from __future__ import annotations


def bolt_runner(bolt_driver):
    def run(query, params=None):
        with bolt_driver.session() as session:
            return [dict(row) for row in session.run(query, **(params or {}))]

    return run


def embedded_runner(connection):
    def run(query, params=None):
        return [dict(row) for row in connection.execute(query, params or {}).fetchall()]

    return run


def as_runner(backend):
    if callable(backend):
        return backend
    if hasattr(backend, "session"):
        return bolt_runner(backend)
    if hasattr(backend, "execute"):
        return embedded_runner(backend)
    raise TypeError(f"unsupported backend: {type(backend)!r}")
