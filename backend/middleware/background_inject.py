"""Inject finished background-task notifications into the conversation.

When the ``bash`` tool decides to background a command (``run_in_background=True``
or a slow heuristic match), it returns a placeholder *immediately* and
spawns a daemon thread to actually run the work. As soon as the worker
finishes, ``BackgroundTaskRunner`` records the result. This middleware
drains the completed queue before the next model call, rendering each
completed task as a ``<task_notification>`` user message so the agent
can react.

Mirrors ``code.py``'s ``collect_background_results`` + injection step.

The notification's ``output`` is pre-truncated by
``background.render_task_notification`` so an extremely chatty job (a
full test suite, ``pip install -v``, ...) doesn't drown the next turn.
The ``LargeToolResultMiddleware`` would not catch this — the body
arrives as a *user message*, not a tool result — so trimming at the
service layer is the simplest place to get it right.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from backend.services import background


class BackgroundInjectMiddleware(AgentMiddleware):
    """Surface completed background tasks before the next model call."""

    def before_model(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        runner = background.get_runner()
        completed = runner.consume_completed()
        if not completed:
            return None
        return {
            "messages": [
                HumanMessage(content=background.render_task_notification(task))
                for task in completed
            ]
        }
