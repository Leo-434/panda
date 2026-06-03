"""Visibility hooks: pre-tool log, post-tool large-output warning, stop counter.

These mirror ``code.py``'s ``log_hook``, ``large_output_hook``, and
``stop_hook``. They are intentionally cheap: a few prints. The logging
target is the configured Rich console (so CLI output stays consistent
with everything else); for the web backend in Phase 9 we'll swap to a
structured logger.

Nothing here mutates state — they're observation-only.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.runtime import Runtime
from langgraph.types import Command
from rich.console import Console

# Default console — single shared instance so every middleware logs to the
# same target. Tests can pass their own Console to silence output.
_default_console = Console(stderr=False, highlight=False)


# Threshold above which we annotate a tool result as "large". Matches code.py.
LARGE_OUTPUT_BYTES = 100_000


class LoggingMiddleware(AgentMiddleware):
    """Pretty-print tool activity and a final stop summary."""

    def __init__(self, console: Console | None = None) -> None:
        super().__init__()
        self._c = console or _default_console
        self._tool_call_count = 0

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        name = request.tool_call["name"]
        self._c.print(f"[grey50][hook] → {name}[/grey50]")
        result = handler(request)
        self._tool_call_count += 1

        # Best-effort large-output warning. ``result`` may be a Command; we
        # only annotate plain ToolMessages to keep this hook safe.
        if isinstance(result, ToolMessage):
            content = result.content if isinstance(result.content, str) else str(result.content)
            if len(content) > LARGE_OUTPUT_BYTES:
                self._c.print(
                    f"[yellow][hook] {name} returned a large output "
                    f"({len(content):,} chars)[/yellow]"
                )
        return result

    def after_agent(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        # Mirrors stop_hook in code.py — total tool calls observed in this
        # invocation. The counter resets per AgentMiddleware instance, but
        # since the agent is rebuilt per CLI session that matches the user's
        # mental model.
        self._c.print(
            f"[grey50][hook] stop: {self._tool_call_count} tool call(s) this run[/grey50]"
        )
        return None
