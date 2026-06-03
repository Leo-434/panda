"""Inject due cron prompts into the conversation before each model call.

The cron scheduler runs on its own background thread (see
``backend.services.cron_scheduler``). When a job's wall-clock minute
matches its expression, the scheduler enqueues the job. This middleware
drains that queue right before the model is invoked, turning each fired
job into a user message tagged ``[Scheduled]``.

This mirrors ``code.py``'s ``consume_cron_queue`` + injection step in
the main agent loop.

Why ``before_model`` and not a polling thread that calls back into the
agent? Because the LangGraph graph is the single point of truth for the
conversation state. Injecting via ``before_model`` keeps every queued
prompt going through the normal middleware stack (compaction, todo
reminder, ...), which is what ``code.py`` got "for free" by doing it
inside its loop.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from backend.services import cron_scheduler


class CronInjectMiddleware(AgentMiddleware):
    """Drain due cron jobs and inject them as ``[Scheduled]`` user messages."""

    def before_model(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        scheduler = cron_scheduler.get_scheduler()
        fired = scheduler.consume_queue()
        if not fired:
            return None
        return {
            "messages": [
                HumanMessage(content=f"[Scheduled] {job.prompt}") for job in fired
            ]
        }
