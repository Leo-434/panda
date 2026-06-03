"""Shared FastAPI dependency providers.

The web backend serves a *single* agent thread per process — exactly
the same model the CLI uses, just exposed over HTTP. We hold one
``Session`` in a module-level variable, populated on app startup.

Why module-level instead of stashed on ``app.state``? Because tests
(and the route modules themselves) consume the session via
``Depends(get_session)`` and overriding ``app.dependency_overrides``
is the FastAPI-blessed way to swap in a stub. A module-level slot
plus the simple accessor below keeps the plumbing minimal.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from backend.runtime.session import Session

_session: Session | None = None


def set_session(session: Session | None) -> None:
    """Install (or clear) the process-wide session.

    Called by the lifespan manager on startup / shutdown. Tests can
    also call this directly when they need a stub session in scope.
    """
    global _session
    _session = session


def get_session() -> Session:
    """FastAPI dependency: hand the active session to a route.

    Raises ``HTTPException(503)`` if startup hasn't completed yet —
    the route itself never has to check.
    """
    if _session is None:
        raise HTTPException(status_code=503, detail="agent session not initialized")
    return _session


# A stub-session contract the tests use. We don't define it as a class
# because the routes only need ``.agent.stream(...)`` and ``.config``.
# Anything duck-compatible works.
StubSessionLike = Any
