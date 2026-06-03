"""``connect_mcp`` and ``list_mcp_servers`` agent-facing tools.

In Phase 5 the lead factory eagerly discovers every configured MCP
server at startup, so the agent normally sees all MCP tools online from
turn one. These two tools exist for the cases the eager path doesn't
cover:

* A server failed at startup and the agent wants to retry.
* The user has tweaked a server's mock data on disk and wants to
  re-discover.
* The agent needs to verify what's currently online before calling a
  destructive tool.
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import mcp_registry


@tool
def list_mcp_servers() -> str:
    """List configured MCP servers and the status of each.

    Output mirrors the system-prompt MCP section: one line per server
    with its connected status and discovered tool names.
    """
    return mcp_registry.render_status_section() or "(no MCP servers configured)"


@tool
def connect_mcp(name: str) -> str:
    """Re-discover an MCP server's tools and mark it enabled.

    Use this when ``list_mcp_servers`` shows a server as disconnected, or
    after editing a server's source. The tool returns whether discovery
    succeeded and the list of tools the server now exposes.

    Args:
        name: The server's short name as listed by ``list_mcp_servers``
            (e.g. ``"docs"``).
    """
    registry = mcp_registry.get_registry()
    if name not in registry.server_names():
        available = ", ".join(registry.server_names()) or "(none)"
        return f"Unknown MCP server {name!r}. Configured: {available}"
    ok, message = registry.discover_one(name)
    return ("Connected — " if ok else "Failed — ") + message


PHASE5_MCP_TOOLS = [list_mcp_servers, connect_mcp]
