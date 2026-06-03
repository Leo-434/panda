"""HTTP API for the agent.

Each module under :mod:`backend.api` owns one router. The top-level
:func:`build_app` in :mod:`backend.server` wires them up. Keeping each
route group small and self-contained means tests can spin up a
``TestClient`` against just one module without dragging the whole app
in (and without a real model handle).

Modules:

* ``deps.py`` — shared FastAPI dependency providers (the global session
  + an injectable hook that tests can override).
* ``routes_chat.py`` — ``POST /chat`` (SSE stream of ``StreamEvent``s).
* ``routes_tasks.py`` — ``GET /tasks`` and ``GET /tasks/{id}``.
* ``routes_teammates.py`` — ``GET /teammates``.
* ``routes_meta.py`` — ``GET /healthz``, ``GET /info``.
"""
