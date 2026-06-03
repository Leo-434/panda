"""Build configured ``create_agent`` instances.

Each phase plugs in its own pieces here:

    Phase 1: filesystem tools + system prompt + checkpointer
    Phase 2: middleware (prompt assembly, permission, logging, todo reminder)
             + the todo_write tool
    Phase 3: + skill / subagent / compact tools, compaction middleware
             (auto summarization + large-tool-result spilling)
    Phase 4: + task graph (5 tools) + worktree (3 tools), custom
             ``LeadAgentState`` with ``active_worktree`` field
    Phase 5: + 2 stdio MCP servers (docs, deploy), eager tool discovery
             with ``mcp__<server>__<tool>`` prefix, ``connect_mcp`` /
             ``list_mcp_servers`` info tools
    Phase 6: + cron scheduler (3 tools, durable JSON), background bash
             via ``run_in_background`` flag + slow heuristic; the
             ``CronInjectMiddleware`` and ``BackgroundInjectMiddleware``
             drain queues into the conversation each turn
    Phase 7: + ``build_teammate_agent(name, role)`` profile (reduced
             tools, no recursion). Lead gains spawn/send/inbox/protocol
             tools and an ``InboxInjectMiddleware``.
    Phase 8: + retry / fallback / reactive-compact / max-tokens
             middleware stack (``backend.middleware.error_recovery``).
             These wrap *every* model call from the outermost layer of
             the stack — they're the first thing built, last thing run
             on top of the inner layers' results.

Middleware order matters — see the comment inside ``build_lead_agent``.
"""

from __future__ import annotations

from langchain.agents import create_agent

from backend.agent.model_builder import build_model
from backend.agent.state import LeadAgentState
from backend.config import settings
from backend.middleware.background_inject import BackgroundInjectMiddleware
from backend.middleware.compaction import (
    LargeToolResultMiddleware,
    build_summarization_middleware,
)
from backend.middleware.cron_inject import CronInjectMiddleware
from backend.middleware.error_recovery import build_error_recovery_middlewares
from backend.middleware.inbox_inject import InboxInjectMiddleware
from backend.middleware.logging_hook import LoggingMiddleware
from backend.middleware.permission import (
    Confirmer,
    PermissionMiddleware,
    auto_deny_confirmer,
)
from backend.middleware.prompt_assembly import PromptAssemblyMiddleware
from backend.middleware.todo_reminder import TodoReminderMiddleware
from backend.services import mcp_registry
from backend.tools.compact import PHASE3_COMPACT_TOOLS
from backend.tools.cron import PHASE6_CRON_TOOLS
from backend.tools.filesystem import PHASE1_TOOLS
from backend.tools.mcp_connect import PHASE5_MCP_TOOLS
from backend.tools.protocol import PHASE7_LEAD_PROTOCOL_TOOLS
from backend.tools.skills import PHASE3_SKILL_TOOLS
from backend.tools.subagent import PHASE3_SUBAGENT_TOOLS
from backend.tools.tasks import PHASE4_TASK_TOOLS
from backend.tools.teammates import PHASE7_LEAD_COMM_TOOLS
from backend.tools.todo import PHASE2_TODO_TOOLS
from backend.tools.web import WEB_TOOLS
from backend.tools.worktree import PHASE4_WORKTREE_TOOLS


def _web_tools_if_configured() -> list:
    """Return the Tavily-backed web tools when ``TAVILY_API_KEY`` is set.

    Skipped entirely otherwise so the model never sees a search tool
    that would always fail. The check reads the live ``settings``
    object on every factory build, so flipping the env var and
    rebuilding the agent is enough to pick the tools up.
    """
    if settings.tavily_api_key.strip():
        return list(WEB_TOOLS)
    return []


def _phase2_tools() -> list:
    """Tools that are always available from Phase 2 onward."""
    return [*PHASE1_TOOLS, *PHASE2_TODO_TOOLS]


def _phase3_tools() -> list:
    """Phase 2 tools + Phase 3's load_skill / task / compact."""
    return [
        *_phase2_tools(),
        *PHASE3_SKILL_TOOLS,
        *PHASE3_SUBAGENT_TOOLS,
        *PHASE3_COMPACT_TOOLS,
    ]


def _phase4_tools() -> list:
    """Phase 3 tools + the task graph and worktree tools."""
    return [*_phase3_tools(), *PHASE4_TASK_TOOLS, *PHASE4_WORKTREE_TOOLS]


def _phase5_tools(include_mcp: bool = True) -> list:
    """Phase 4 tools + MCP control tools + eagerly-discovered MCP tools.

    ``include_mcp=False`` skips the MCP discovery step entirely. Used by
    tests that don't want to spawn the stdio servers (and would
    otherwise pay the per-test startup cost).
    """
    tools = [*_phase4_tools(), *PHASE5_MCP_TOOLS]
    if include_mcp:
        tools.extend(mcp_registry.discover_all_tools_at_startup())
    return tools


def _phase6_tools(include_mcp: bool = True) -> list:
    """Phase 5 tools + cron tools (background bash is built into PHASE1_TOOLS)."""
    return [*_phase5_tools(include_mcp=include_mcp), *PHASE6_CRON_TOOLS]


def _phase7_tools(include_mcp: bool = True) -> list:
    """Phase 6 tools + lead-side teammate / protocol tools + (F9) web tools."""
    return [
        *_phase6_tools(include_mcp=include_mcp),
        *PHASE7_LEAD_COMM_TOOLS,
        *PHASE7_LEAD_PROTOCOL_TOOLS,
        *_web_tools_if_configured(),
    ]


def _phase3_middleware(model, confirmer: Confirmer | None) -> list:
    """Middleware list for the lead agent (Phase 3 onward).

    Order matters. In LangGraph, the *first* middleware in the list is the
    outermost wrapper — its ``wrap_tool_call`` / ``wrap_model_call`` runs
    first, and it gets the *final* result from inner layers. Concretely:

    1. **Error-recovery stack (Phase 8)** — outermost so retry sees the
       raw transport failure, fallback sees retries-exhausted, reactive-
       compact sees ``prompt_too_long``, and max-tokens sees the
       finished AIMessage. Composed in
       ``build_error_recovery_middlewares()`` in this exact order:
       ``ModelRetryMiddleware → ModelFallbackMiddleware →
       ReactiveCompactMiddleware → MaxTokensEscalationMiddleware``.
       All four target ``wrap_model_call``; they don't see tool calls.
    2. **PromptAssemblyMiddleware** — runs on the latest state (post-
       injection from cron/background/inbox in later phases) when
       rebuilding the system prompt.
    3. **CronInjectMiddleware** — drains the cron queue into messages.
    4. **BackgroundInjectMiddleware** — drains completed bg tasks into
       ``<task_notification>`` messages. Both injectors run *before*
       summarization so the new content is part of the next compaction
       window if needed.
    5. **InboxInjectMiddleware** — drains the lead's mailbox so any
       teammate chatter / protocol replies are part of this turn's
       context. Routed protocol responses also update the
       ``ProtocolRegistry``.
    6. **SummarizationMiddleware** — auto-compaction.
    7. **TodoReminderMiddleware** — reminder lands in messages *before*
       the model is invoked.
    8. **LoggingMiddleware** — outer of the tool-call wrappers, so every
       attempted tool call is logged including denials.
    9. **LargeToolResultMiddleware** — between Logging and Permission;
       only kicks in when a tool *actually executed* (Permission allowed
       it) and produced a >threshold body. Spills to disk and replaces
       inline content with a pointer.
    10. **PermissionMiddleware** — innermost, immediately above the actual
        tool execution.
    """
    return [
        *build_error_recovery_middlewares(),
        PromptAssemblyMiddleware(),
        CronInjectMiddleware(),
        BackgroundInjectMiddleware(),
        InboxInjectMiddleware(),
        build_summarization_middleware(model),
        TodoReminderMiddleware(),
        LoggingMiddleware(),
        LargeToolResultMiddleware(),
        # Lead-agent permission HITL strategy:
        #   confirmer present (CLI):    synchronous terminal prompt
        #   confirmer is None (web):    LangGraph ``interrupt()`` →
        #                               ``permission_required`` SSE event,
        #                               resumed via ``POST /chat/resume``.
        # Tests that explicitly want auto-deny pass ``auto_deny_confirmer``.
        PermissionMiddleware(confirmer=confirmer),
    ]


def build_lead_agent(
    checkpointer=None,
    confirmer: Confirmer | None = None,
    include_mcp: bool = True,
):
    """Construct the lead agent.

    Args:
        checkpointer: A LangGraph checkpointer (``SqliteSaver``, etc.).
            ``None`` means no persistence (fine for tests).
        confirmer: Callback for the permission middleware's HITL prompts.
            CLI passes a real terminal prompt; tests pass an autodecide
            stub. ``None`` falls back to ``auto_deny_confirmer`` (safe
            default for non-interactive runs).
        include_mcp: When ``True`` (default), eagerly discover all
            configured MCP servers' tools at startup so the agent has
            them available from turn one. Set to ``False`` for tests
            that want to skip the stdio server cost.

    Returns:
        A compiled ``create_agent`` graph. Call ``.stream(...)`` /
        ``.astream(...)`` / ``.invoke(...)`` on the result.
    """
    model = build_model()
    return create_agent(
        model=model,
        tools=_phase7_tools(include_mcp=include_mcp),
        # The PromptAssemblyMiddleware overrides this every turn — but
        # passing a non-empty seed keeps create_agent happy when no
        # middleware is registered (used by tests of earlier phases).
        system_prompt="(replaced by PromptAssemblyMiddleware each turn)",
        middleware=_phase3_middleware(model, confirmer),
        # Custom state schema adds the ``active_worktree`` field that
        # claim_task / complete_task update via Command, and that
        # PromptAssemblyMiddleware reads to surface a section.
        state_schema=LeadAgentState,
        checkpointer=checkpointer,
    )


# === Phase 7: teammate profile ===============================================


def _teammate_tools() -> list:
    """Tools available to a teammate.

    Deliberately *narrower* than the lead's:

    * Filesystem (bash / read / write / edit / glob).
    * Task graph (5 tools): claim/complete tasks, inspect the queue.
    * Worktree (3 tools): a teammate may need to manage its own work
      directory.
    * Skill loading + todo_write for self-management.
    * ``send_message`` to talk back to the lead.
    * ``submit_plan`` (Phase 7) to gate execution on lead approval.

    Excluded on purpose:

    * ``task`` (subagent), ``compact``, ``connect_mcp`` /
      ``list_mcp_servers``, all cron tools — those are coordination
      concerns owned by the lead.
    * Any teammate or protocol tool — teammates do not spawn other
      teammates and do not approve plans (that's the lead's job).
    """
    # Imported here, not at module top, because tools/teammates.py and
    # tools/protocol.py import this module's ``build_model``; doing the
    # import lazily breaks any latent circular reference cleanly.
    from backend.tools.protocol import TEAMMATE_PROTOCOL_TOOLS
    from backend.tools.teammates import TEAMMATE_COMM_TOOLS

    return [
        *PHASE1_TOOLS,
        *PHASE2_TODO_TOOLS,
        *PHASE3_SKILL_TOOLS,
        *PHASE4_TASK_TOOLS,
        *PHASE4_WORKTREE_TOOLS,
        *TEAMMATE_COMM_TOOLS,  # send_message
        *TEAMMATE_PROTOCOL_TOOLS,  # submit_plan
        # F9: teammates that do research need the web too. Same gate
        # as the lead — only registered when TAVILY_API_KEY is set.
        *_web_tools_if_configured(),
    ]


def _teammate_system_prompt(name: str, role: str) -> str:
    return (
        f"You are '{name}', a teammate in the learn-agent multi-agent "
        f"system. Your role: {role}.\n\n"
        "How you work:\n"
        "* The lead delegates tasks via the task graph and via inbox "
        "messages tagged ``[Inbox from lead]``.\n"
        "* When you finish a task, call ``complete_task`` and send a "
        "short summary to the lead with ``send_message(to='lead', ...)``.\n"
        "* For non-trivial work, call ``submit_plan`` BEFORE doing "
        "anything else. Your execution will pause until the lead approves "
        "or rejects. After approval, proceed; after rejection, revise.\n"
        "* If a task you've claimed has a worktree, run all file "
        "operations against absolute paths under that worktree.\n"
        "* You cannot spawn other teammates or call ``compact``. If "
        "you're stuck, ``send_message`` to lead asking for guidance."
    )


def build_teammate_agent(name: str, role: str):
    """Build a per-teammate ``create_agent`` instance.

    No checkpointer (each teammate's history is owned by its
    ``TeammateRuntime``), no MCP, and a teammate-specific tool set.
    """
    model = build_model()
    return create_agent(
        model=model,
        tools=_teammate_tools(),
        system_prompt=_teammate_system_prompt(name, role),
        # We reuse the same middleware stack as the lead minus the
        # cron / background / inbox injectors — teammates have their
        # own out-of-band loop and don't need them. The Phase 8
        # error-recovery stack still wraps the outermost layer so a
        # transient 429 or an oversized prompt doesn't kill a teammate.
        middleware=[
            *build_error_recovery_middlewares(),
            PromptAssemblyMiddleware(),
            build_summarization_middleware(model),
            TodoReminderMiddleware(),
            LoggingMiddleware(),
            LargeToolResultMiddleware(),
            # Teammates run autonomously; no human is at the terminal
            # to approve a destructive call, so we wire auto-deny rather
            # than ``interrupt()``. A teammate that genuinely needs a
            # destructive operation should ``submit_plan`` for the lead
            # to review first.
            PermissionMiddleware(confirmer=auto_deny_confirmer),
        ],
        state_schema=LeadAgentState,
    )
