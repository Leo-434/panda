"""MCP server registry.

Owns the catalogue of stdio MCP servers shipped with this project, the
state of which ones are *enabled*, and the discovery+rename layer that
turns a raw ``MultiServerMCPClient`` into LangChain tools whose names
match the project convention ``mcp__<server>__<tool>``.

## Why a registry?

Three reasons:

1. **Single source of truth.** Server configs live in one dict; the
   factory and the CLI both consult it.
2. **Stateful enable/disable.** ``connect_mcp`` flips a server from
   "configured but inactive" to "enabled". A wrap-style middleware
   could later gate calls on this; in Phase 5 the agent simply sees the
   status reflected in its system prompt.
3. **Synchronous interface.** ``MultiServerMCPClient.get_tools`` is
   async; the agent factory and tools are sync. The registry hides
   ``asyncio.run`` so callers don't have to think about it.

## Lifecycle

* At factory build time we **eagerly discover** the tools of every
  configured server. The MCP client is *stateless by default* — each
  tool invocation respawns the server briefly, so keeping a long-lived
  session isn't necessary.
* The *enabled* set starts containing every server that successfully
  produced tools at startup. ``connect_mcp(name)`` re-runs discovery
  for a single server and re-marks it enabled if successful;
  ``disconnect_mcp`` removes it (informational; tools are still
  registered with the agent until rebuild).
"""

from __future__ import annotations

import asyncio
import re
import sys
import threading
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.sessions import StdioConnection

from backend.config import WORKDIR

# --- server catalogue --------------------------------------------------------


def _stdio(module: str) -> StdioConnection:
    """Build a ``StdioConnection`` that spawns one of our mock servers."""
    return {
        "transport": "stdio",
        "command": sys.executable,
        # ``-m mcp_servers.<module>`` — works regardless of where the user
        # invokes the CLI from, because we set ``cwd`` to the project root.
        "args": ["-m", f"mcp_servers.{module}"],
        "cwd": str(WORKDIR),
    }


MCP_SERVER_CONFIGS: dict[str, StdioConnection] = {
    "docs": _stdio("docs_server"),
    "deploy": _stdio("deploy_server"),
}
"""Known MCP servers shipped with the project. Names become tool prefixes."""


# --- name normalization ------------------------------------------------------

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]")


def _normalize(name: str) -> str:
    """Coerce ``name`` into ``[a-zA-Z0-9_-]+`` (matches ``code.py`` semantics)."""
    return _SAFE_NAME_RE.sub("_", name)


def prefixed_tool_name(server_name: str, tool_name: str) -> str:
    """Return the project-convention tool name ``mcp__<server>__<tool>``."""
    return f"mcp__{_normalize(server_name)}__{_normalize(tool_name)}"


# --- async runner that survives "no running loop" ----------------------------


def _run_async(coro):
    """Run ``coro`` to completion regardless of whether a loop is already running.

    LangChain's environment may or may not have a running event loop. The
    safest portable bridge is to spawn a one-shot thread with its own loop
    when an outer loop exists, and use ``asyncio.run`` otherwise.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # No outer loop — straightforward.
        return asyncio.run(coro)

    # An outer loop is running (e.g. inside Jupyter). Run in a side thread.
    result_box: dict[str, Any] = {}

    def _runner() -> None:
        try:
            result_box["value"] = asyncio.run(coro)
        except BaseException as e:  # noqa: BLE001
            result_box["error"] = e

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join()
    if "error" in result_box:
        raise result_box["error"]
    return result_box.get("value")


def _make_sync_bridge(tool: BaseTool):
    """Return a callable that runs ``tool.coroutine`` via ``_run_async``.

    ``langchain-mcp-adapters`` returns ``StructuredTool`` instances whose
    ``func`` is ``None`` and whose ``coroutine`` does the real work.
    LangGraph's default tool node calls ``tool.invoke`` synchronously,
    which raises ``NotImplementedError`` on async-only tools. We attach a
    sync ``func`` that delegates to the same coroutine — the async path
    is unaffected.
    """
    coroutine = tool.coroutine

    def _sync(*args, **kwargs):
        return _run_async(coroutine(*args, **kwargs))

    # Preserve a useful repr for debugging.
    _sync.__name__ = f"sync_bridge__{tool.name}"
    return _sync


# --- registry state ----------------------------------------------------------


class MCPRegistry:
    """Single, process-local source of MCP truth."""

    def __init__(self) -> None:
        self._configs: dict[str, StdioConnection] = dict(MCP_SERVER_CONFIGS)
        self._tools_by_server: dict[str, list[BaseTool]] = {}
        self._enabled: set[str] = set()
        self._discovery_errors: dict[str, str] = {}

    # configuration ---------------------------------------------------------

    def server_names(self) -> list[str]:
        return sorted(self._configs.keys())

    def is_enabled(self, name: str) -> bool:
        return name in self._enabled

    def connected_servers(self) -> list[str]:
        return sorted(self._enabled)

    def discovery_error(self, name: str) -> str | None:
        return self._discovery_errors.get(name)

    # tool aggregation ------------------------------------------------------

    def all_tools(self) -> list[BaseTool]:
        """Every discovered MCP tool, regardless of enabled state.

        Tools that belong to disabled servers are still returned so the
        ``create_agent`` graph (which is compiled once) doesn't lose them
        when the user toggles a server. The factory is responsible for
        registering this whole set.
        """
        out: list[BaseTool] = []
        for name in sorted(self._tools_by_server):
            out.extend(self._tools_by_server[name])
        return out

    def tools_for(self, name: str) -> list[BaseTool]:
        return list(self._tools_by_server.get(name, []))

    # discovery -------------------------------------------------------------

    def discover_all(self) -> None:
        """(Re-)run discovery for every configured server.

        Called once at factory build time. Errors per server are recorded
        in ``_discovery_errors``; we never raise — a misbehaving MCP
        server should not stop the agent from coming up.
        """
        for name in self._configs:
            self.discover_one(name)

    def discover_one(self, name: str) -> tuple[bool, str]:
        """Re-run discovery for a single server. Returns ``(ok, message)``."""
        if name not in self._configs:
            return False, f"unknown MCP server {name!r}"

        client = MultiServerMCPClient(connections={name: self._configs[name]})
        try:
            raw_tools: list[BaseTool] = _run_async(client.get_tools(server_name=name))
        except Exception as e:  # noqa: BLE001 — many failure modes; we report.
            self._discovery_errors[name] = f"{type(e).__name__}: {e}"
            self._enabled.discard(name)
            self._tools_by_server.pop(name, None)
            return False, f"discovery failed: {e}"

        renamed: list[BaseTool] = []
        for tool in raw_tools:
            # ``BaseTool.name`` is a Pydantic field; mutating it on a
            # StructuredTool is the cheapest way to enforce our convention.
            original = tool.name
            tool.name = prefixed_tool_name(name, original)
            # langchain-mcp-adapters returns async-only ``StructuredTool``s
            # (they ship a ``coroutine`` but no ``func``). LangGraph's
            # default agent loop runs ``tool.invoke`` synchronously —
            # which raises ``NotImplementedError`` on async-only tools.
            # We bridge by setting a sync ``func`` that runs the existing
            # async path through ``_run_async``. The async path is
            # untouched, so ``astream`` / ``ainvoke`` still take the
            # native async route without an extra hop.
            if tool.func is None and tool.coroutine is not None:
                tool.func = _make_sync_bridge(tool)
            renamed.append(tool)

        self._tools_by_server[name] = renamed
        self._enabled.add(name)
        self._discovery_errors.pop(name, None)
        return True, f"connected: {name} → {[t.name for t in renamed]}"

    def disable(self, name: str) -> bool:
        """Mark a server as disabled. Tools stay registered with the agent."""
        if name not in self._enabled:
            return False
        self._enabled.discard(name)
        return True


# --- module-level singleton --------------------------------------------------

_registry: MCPRegistry | None = None


def get_registry() -> MCPRegistry:
    """Return the process-wide ``MCPRegistry`` (lazy-initialized)."""
    global _registry
    if _registry is None:
        _registry = MCPRegistry()
    return _registry


def reset_registry() -> None:
    """Test helper: drop the singleton so each test gets a fresh state."""
    global _registry
    _registry = None


# --- convenience API used by the factory and tools --------------------------


def discover_all_tools_at_startup() -> list[BaseTool]:
    """Eagerly discover every configured MCP server's tools at factory time.

    Returns the merged list. Failures are silent at this layer — they're
    recorded in the registry's per-server error map and surfaced via the
    ``list_mcp_servers`` tool / system prompt section.
    """
    registry = get_registry()
    registry.discover_all()
    return registry.all_tools()


def render_status_section() -> str:
    """One-paragraph MCP section for the system prompt. ``""`` when no servers."""
    registry = get_registry()
    names = registry.server_names()
    if not names:
        return ""
    lines = ["MCP servers:"]
    for name in names:
        if registry.is_enabled(name):
            tool_names = [t.name for t in registry.tools_for(name)]
            lines.append(
                f"  - {name}: connected — tools: "
                + (", ".join(tool_names) if tool_names else "(none)")
            )
        else:
            err = registry.discovery_error(name)
            suffix = f" (last error: {err})" if err else " (call connect_mcp to enable)"
            lines.append(f"  - {name}: disconnected{suffix}")
    return "\n".join(lines)
