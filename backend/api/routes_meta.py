"""Meta routes: ``GET /healthz`` and ``GET /info``.

* ``/healthz`` — for orchestrators (k8s, docker-compose). 200 means
  the process is up; 503 means startup hasn't finished.
* ``/info`` — small JSON describing the running agent: model id, MCP
  servers, current thread, available tools. Useful as a smoke check
  in tests and a "what am I talking to?" view in the future UI.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.api.deps import get_session
from backend.config import model_identifier
from backend.runtime.session import Session
from backend.services import mcp_registry

router = APIRouter()


@router.get("/healthz")
def healthz(_: Session = Depends(get_session)) -> dict[str, Any]:
    """Liveness probe. The dependency forces a 503 if startup failed."""
    return {"status": "ok"}


@router.get("/info")
def info(session: Session = Depends(get_session)) -> dict[str, Any]:
    """Describe the running agent.

    Best-effort: tool listing comes from the compiled graph's metadata
    when available; otherwise we return an empty list rather than
    error out, since the UI can fall back to other endpoints.
    """
    tool_names: list[str] = []
    try:
        # ``create_agent`` returns a compiled graph; its ``nodes``
        # graph contains a "tools" node with the tool registry. We
        # don't depend on a specific shape — best-effort introspection.
        graph = session.agent
        for attr in ("get_graph", "_graph"):
            obj = getattr(graph, attr, None)
            if callable(obj):
                obj = obj()
            if obj is not None and hasattr(obj, "nodes"):
                # Pull tool names out if the structure exposes them.
                tools_node = getattr(obj, "nodes", {}).get("tools")
                if tools_node is not None and hasattr(tools_node, "tools_by_name"):
                    tool_names = sorted(tools_node.tools_by_name.keys())
                    break
    except Exception:  # noqa: BLE001
        tool_names = []

    registry = mcp_registry.get_registry()
    return {
        "model": model_identifier(),
        "thread_id": session.thread_id,
        "checkpoint_db": str(session.db_path),
        "mcp_servers": [
            {
                "name": name,
                "enabled": registry.is_enabled(name),
                "tool_count": len(registry.tools_for(name)),
                "error": registry.discovery_error(name),
            }
            for name in registry.server_names()
        ],
        "tools": tool_names,
    }
