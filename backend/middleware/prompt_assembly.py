"""Dynamic system-prompt assembly.

In ``code.py`` the system prompt is rebuilt on every turn from live state
(skills catalog, MEMORY.md, current time, connected MCP servers, active
teammates, active worktree, ...). LangChain's
``create_agent(system_prompt=...)`` is static, so we reproduce the live
behavior with a ``wrap_model_call`` middleware that mutates
``request.system_message`` before each model call.

Each section is a small builder function so later phases can plug their
own context in (Phase 5 → MCP, Phase 7 → teammates) without touching
this file. Sections may be plain string builders or
``state -> str | None`` builders that read from the live AgentState.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.messages import SystemMessage

from backend.agent.prompt import IDENTITY, TOOL_GUIDANCE, workspace_section
from backend.services import (
    mcp_registry,
    memory_store,
    protocol as protocol_service,
    skill_registry,
    teammate_runtime,
)

if TYPE_CHECKING:
    pass


# --- section builders --------------------------------------------------------


def _time_section(_state: dict[str, Any]) -> str:
    return f"Current time: {datetime.now().isoformat(timespec='seconds')}"


def _skills_section(_state: dict[str, Any]) -> str:
    catalog = skill_registry.render_catalog(skill_registry.scan_skills())
    return (
        "Skills catalog (load with the `load_skill` tool when relevant):\n"
        + catalog
    )


def _memory_section(_state: dict[str, Any]) -> str:
    body = memory_store.read_memory().strip()
    if not body:
        return ""
    return "Long-term memory (from .memory/MEMORY.md):\n" + body


def _active_worktree_section(state: dict[str, Any]) -> str:
    """Surface the bound worktree when the lead has claimed a task with one."""
    path = state.get("active_worktree")
    if not path:
        return ""
    return (
        f"Active worktree: {path}\n"
        "Run file edits and bash commands against absolute paths under that "
        "directory while this is set."
    )


def _mcp_status_section(_state: dict[str, Any]) -> str:
    """Status of every configured MCP server (Phase 5)."""
    return mcp_registry.render_status_section()


def _active_teammates_section(_state: dict[str, Any]) -> str:
    """List currently-running teammates (Phase 7)."""
    actives = teammate_runtime.list_active()
    if not actives:
        return ""
    lines = ["Active teammates (talk to them with send_message / request_*):"]
    for rt in actives:
        suffix = ""
        if rt.waiting_plan_request_id:
            suffix = f" — waiting on plan {rt.waiting_plan_request_id}"
        lines.append(f"  - {rt.name} ({rt.role}){suffix}")
    return "\n".join(lines)


def _pending_protocol_section(_state: dict[str, Any]) -> str:
    """Surface any open protocol handshakes (Phase 7).

    Reads the in-memory ``ProtocolRegistry``; pending plan-approval
    requests in particular are time-sensitive — the lead should know
    they're waiting.
    """
    pending = [s for s in protocol_service.get_protocol().list_pending()
               if s.status == "pending"]
    if not pending:
        return ""
    lines = ["Pending protocol requests:"]
    for state in pending:
        line = (
            f"  - {state.request_id}: {state.type} "
            f"({state.sender} → {state.target})"
        )
        if state.type == "plan_approval":
            preview = state.payload[:120]
            line += f" — review with review_plan({state.request_id!r}, ...). plan: {preview}"
        lines.append(line)
    return "\n".join(lines)


# --- middleware --------------------------------------------------------------


SectionBuilder = Callable[[dict[str, Any]], str]


class PromptAssemblyMiddleware(AgentMiddleware):
    """Rebuild the system prompt before every model call.

    The default section list mirrors ``code.py``'s ``assemble_system_prompt``.
    Phase 5/7 will add MCP and teammate sections via the ``extra_sections``
    kwarg without touching this class.
    """

    def __init__(self, extra_sections: list[SectionBuilder] | None = None) -> None:
        super().__init__()
        self._sections: list[SectionBuilder] = [
            lambda _s: IDENTITY,
            lambda _s: TOOL_GUIDANCE,
            lambda _s: workspace_section(),
            _time_section,
            _skills_section,
            _memory_section,
            _active_worktree_section,
            _mcp_status_section,
            _active_teammates_section,
            _pending_protocol_section,
        ]
        if extra_sections:
            self._sections.extend(extra_sections)

    def _render(self, state: dict[str, Any] | None = None) -> str:
        state = state or {}
        rendered = [s(state) for s in self._sections]
        return "\n\n".join(part for part in rendered if part)

    def wrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], ModelResponse],
    ) -> ModelResponse:
        # Replace just the system message; leave everything else untouched.
        # ``override`` returns a new ``ModelRequest`` — direct attribute
        # assignment is deprecated in LangChain 1.x.
        new_request = request.override(
            system_message=SystemMessage(content=self._render(request.state))
        )
        return handler(new_request)
