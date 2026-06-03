"""Nudge the agent to keep its todo list fresh.

Mirrors ``code.py``'s ``rounds_since_todo`` counter:

* Every model call increments a counter.
* A successful ``todo_write`` tool call resets it.
* Once the counter crosses ``threshold``, a one-shot reminder system
  message is appended before the next model call. The counter resets to
  zero so we don't spam.

The reminder is a *system-style* user message (``HumanMessage`` with a
``<reminder>`` tag) so the model treats it as ambient instruction, not as
new user intent. We use ``HumanMessage`` rather than ``SystemMessage``
because ``PromptAssemblyMiddleware`` already owns the system slot.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.runtime import Runtime

DEFAULT_THRESHOLD = 3


class TodoReminderMiddleware(AgentMiddleware):
    """Inject a one-line reminder when too many turns pass without ``todo_write``."""

    def __init__(
        self,
        tool_name: str = "todo_write",
        threshold: int = DEFAULT_THRESHOLD,
    ) -> None:
        super().__init__()
        self._tool_name = tool_name
        self._threshold = threshold
        self._rounds_since = 0
        self._reminder_pending = False

    # Counter management ------------------------------------------------------

    def after_model(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        # Inspect the most recent assistant message: if it called todo_write
        # we reset; otherwise we increment and possibly arm the reminder.
        last = state["messages"][-1] if state.get("messages") else None
        if last is not None and getattr(last, "tool_calls", None):
            for call in last.tool_calls or []:
                call_name = call.get("name") if isinstance(call, dict) else getattr(call, "name", None)
                if call_name == self._tool_name:
                    self._rounds_since = 0
                    self._reminder_pending = False
                    return None

        self._rounds_since += 1
        if self._rounds_since >= self._threshold:
            self._reminder_pending = True
            self._rounds_since = 0
        return None

    def before_model(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        # If we just observed a todo_write tool result, treat that as a
        # reset too — covers the edge case where after_model didn't see
        # the tool_call (e.g. middleware composition order).
        last = state["messages"][-1] if state.get("messages") else None
        if isinstance(last, ToolMessage) and last.name == self._tool_name:
            self._rounds_since = 0
            self._reminder_pending = False
            return None

        if not self._reminder_pending:
            return None
        self._reminder_pending = False
        return {
            "messages": [
                HumanMessage(
                    content=(
                        "<reminder>It has been a few turns since you last "
                        "updated your todo list. Call `todo_write` to "
                        "reflect current progress.</reminder>"
                    )
                )
            ]
        }
