"""FastAPI application entry point (Phase 9; F7 mounts frontend bundle).

Run via:

    uv run uvicorn backend.server:app

The app builds a single :class:`backend.runtime.session.Session` on
startup and exposes it through the routes under :mod:`backend.api`.
The CLI is unchanged — it builds its own session in ``backend.cli``.
Both share the same agent factory, services, and middleware.

The web backend is *single-tenant*: one session per process. That's
sufficient for the local-deployment use case and lines up with the
SqliteSaver checkpointer's threading model. A multi-tenant variant
would slot in here by replacing the lifespan-built session with a
per-thread cache keyed by ``thread_id``.

Phase F7 (frontend deploy): when ``frontend/dist`` is present
(produced by ``npm run build``) the SPA is served from the same
process — JSON routes (``/chat``, ``/healthz``, ``/threads``, ...)
keep their priority because they're registered first; everything
else falls through to ``index.html`` so React Router can take over.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api import deps as api_deps
from backend.api.routes_chat import router as chat_router
from backend.api.routes_meta import router as meta_router
from backend.api.routes_pending import router as pending_router
from backend.api.routes_protocol import router as protocol_router
from backend.api.routes_runtime import router as runtime_router
from backend.api.routes_tasks import router as tasks_router
from backend.api.routes_teammates import router as teammates_router
from backend.api.routes_threads import router as threads_router
from backend.config import settings
from backend.runtime.session import open_session

logger = logging.getLogger("learn-agent.server")


# Path to the built frontend bundle, relative to the repo root. When
# present (``npm run build`` was run) the SPA is served from the same
# process; when absent (dev mode), only the API is exposed and the
# Vite dev server proxies to it.
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Build the session on startup, clear it on shutdown.

    HITL strategy: when no terminal-confirmer is wired (this case),
    ``PermissionMiddleware`` calls ``langgraph.types.interrupt`` and
    surfaces a ``permission_required`` SSE event. The frontend
    approves/denies via ``POST /chat/resume`` (Phase F5b).
    """
    logger.info("learn-agent server starting up")
    session = open_session()
    api_deps.set_session(session)
    try:
        yield
    finally:
        logger.info("learn-agent server shutting down")
        api_deps.set_session(None)
        # Best-effort close on the SqliteSaver context manager. The
        # checkpointer may still be referenced by the agent graph's
        # closures; SQLite tolerates a late connection close.
        try:
            cm = getattr(session.checkpointer, "_cm", None)
            if cm is not None:
                cm.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass


def _mount_frontend(app: FastAPI) -> None:
    """Serve the built SPA from the same process.

    No-op if ``frontend/dist`` doesn't exist yet (development before
    the first ``npm run build``).

    Strategy:

    * ``/assets/*`` → ``StaticFiles`` with the long-cached hashed bundle.
    * Top-level files (``/favicon.ico``, ``/index.html``) → served
      directly when present.
    * Everything else that *didn't* match an API route falls back to
      ``index.html`` so React Router can resolve ``/c/<id>`` etc.

    This mount runs **after** all API routers have been included, so
    JSON endpoints like ``/healthz`` and ``/chat`` keep priority.
    """
    index_html = FRONTEND_DIST / "index.html"
    if not index_html.exists():
        logger.info(
            "frontend bundle missing at %s — API only (run `npm run build` to enable SPA)",
            FRONTEND_DIST,
        )
        return

    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount(
            "/assets",
            StaticFiles(directory=assets_dir),
            name="frontend-assets",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def _spa_fallback(full_path: str) -> FileResponse:
        """Serve a static file if it exists, else ``index.html``.

        ``full_path`` is the URL after ``/``. It can be:

        * ``""``          → ``/`` → serve index.html
        * ``"vite.svg"``  → top-level static file → serve it
        * ``"c/abc123"``  → React-Router route → serve index.html
        * ``"docs"``      → FastAPI's swagger UI is registered earlier
                            and matches before us, so we never see it.
        """
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_html)


def build_app() -> FastAPI:
    """Construct the FastAPI app.

    Factored out of module scope so tests can build a fresh app per
    fixture and inject overrides via ``app.dependency_overrides``.
    """
    app = FastAPI(
        title="learn-agent",
        description=(
            "HTTP API for the learn-agent coding agent. POST /chat to talk to "
            "the agent, GET /tasks and /teammates to inspect runtime state."
        ),
        version="0.1.0",
        lifespan=_lifespan,
    )

    # Permissive CORS for local development; tighten before deploying
    # publicly. The frontend will live at a different port during dev.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(meta_router, tags=["meta"])
    app.include_router(chat_router, tags=["chat"])
    app.include_router(threads_router, tags=["threads"])
    app.include_router(tasks_router, tags=["tasks"])
    app.include_router(teammates_router, tags=["teammates"])
    app.include_router(protocol_router, tags=["protocol"])
    app.include_router(runtime_router, tags=["runtime"])
    app.include_router(pending_router, tags=["runtime"])

    # Frontend mount runs LAST so its catch-all doesn't shadow APIs.
    _mount_frontend(app)

    return app


app = build_app()


def run() -> None:  # pragma: no cover — convenience for ``python -m backend.server``
    """Start uvicorn programmatically using ``HOST`` / ``PORT`` from settings."""
    import uvicorn

    uvicorn.run(
        "backend.server:app",
        host=settings.host,
        port=settings.port,
        log_level="info",
    )


if __name__ == "__main__":  # pragma: no cover
    run()
