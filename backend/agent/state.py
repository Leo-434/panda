"""Custom AgentState extension.

LangChain's default ``AgentState`` is a ``TypedDict`` with a single
``messages`` key. We extend it with project-specific scratch fields so
middleware can read and write them through the standard graph reducer.

Phase 4 introduces:

* ``active_worktree`` — the absolute path of the worktree the lead is
  currently focused on (set when ``claim_task`` surfaces a bound
  worktree). Phase 7 teammates will use this to switch their tool
  ``cwd``; Phase 4 just shows it in the system prompt.

Adding a new field is a two-step recipe:

1. Add a ``NotRequired`` entry here.
2. Pass ``state_schema=LeadAgentState`` to ``create_agent`` (already
   wired in :mod:`backend.agent.factory`).

Middleware can then ``return {"my_field": value}`` from any node-style
hook, or ``Command(update={"my_field": value})`` from a wrap-style hook.
"""

from __future__ import annotations

from typing import NotRequired

from langchain.agents.middleware import AgentState


class LeadAgentState(AgentState):
    """Project-specific extension of LangChain's default agent state."""

    # Absolute path of the worktree the lead is focused on, if any.
    active_worktree: NotRequired[str | None]
