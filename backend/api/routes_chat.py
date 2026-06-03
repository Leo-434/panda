"""``POST /chat``, ``POST /chat/resume`` and ``POST /agent/tick``.

* ``/chat`` sends a fresh user message.
* ``/chat/resume`` resumes a turn that paused on a permission-required
  interrupt (Phase F5b HITL).
* ``/agent/tick`` (this iteration) runs the agent against an empty
  input so middleware-injected messages (cron / background-task /
  inbox) get a real model turn — without this the lead stays silent
  during idle periods. Fast-paths to ``end`` when nothing is queued.

Request body for ``/chat``: ``{"message": "<user line>", "thread_id": "<optional>"}``

Request body for ``/chat/resume``: ``{"approve": bool, "feedback": "<optional>",
"thread_id": "<optional>"}``

Request body for ``/agent/tick``: ``{"thread_id": "<optional>"}``

Response: ``text/event-stream``. Each line of the response is one of:

* ``event: text\\ndata: {"text": "..."}``
* ``event: tool_call\\ndata: {"name": "...", "args": {...}, "tool_call_id": "..."}``
* ``event: tool_result\\ndata: {"name": "...", "tool_call_id": "...", "content": "..."}``
* ``event: permission_required\\ndata: {"tool_name": "...", "args": {...},
  "reason": "...", "interrupt_id": "..."}``
* ``event: error\\ndata: {"message": "..."}``
* ``event: end\\ndata: {}``

The final ``end`` event is a sentinel so a browser can close its
``EventSource`` cleanly even when the stream finished without errors.

Why SSE and not WebSockets:

* the conversation is one-way (server → client) until the user sends a
  new message, which is a separate POST. SSE is the simpler match.
* SSE rides on a normal HTTP/2 connection so it works through every
  proxy a CLI deployment might land behind.
* ``EventSource`` reconnects automatically on transient drops; we
  don't need to re-implement that.

The route reuses the same ``iter_events`` adapter as the CLI, so adding
a new event type means changing exactly one place.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from backend.api.deps import get_session
from backend.runtime.session import Session
from backend.runtime.streaming import StreamEvent, iter_events
from backend.services import background, cron_scheduler, message_bus

router = APIRouter()


class ChatRequest(BaseModel):
    """Body for ``POST /chat``."""

    message: str = Field(..., description="The user's prompt.")
    thread_id: str | None = Field(
        default=None,
        description=(
            "Optional override for the LangGraph thread_id. When omitted, "
            "the server's default session thread is used. Specifying a "
            "different id starts (or resumes) a separate conversation "
            "history within the same checkpointer."
        ),
    )


class ResumeRequest(BaseModel):
    """Body for ``POST /chat/resume``.

    Sent by the frontend after the user clicks Approve/Deny on a
    permission-required dialog. The ``approve`` flag and optional
    feedback are forwarded to the paused interrupt as
    ``Command(resume={"approve": ..., "feedback": ...})``.
    """

    approve: bool = Field(..., description="Whether the user approved the tool call.")
    feedback: str | None = Field(
        default=None,
        description="Optional message recorded with a denial.",
    )
    thread_id: str | None = Field(
        default=None,
        description="Override the session's default thread_id (must match the paused turn).",
    )


class TickRequest(BaseModel):
    """Body for ``POST /agent/tick``.

    Empty payload. The frontend's ``useAgentTick`` hook posts this
    when ``GET /pending`` reports a non-empty queue and no chat turn
    is in flight, so the lead consumes cron / background-task /
    inbox messages and surfaces a real AI reply.
    """

    thread_id: str | None = Field(
        default=None,
        description="Override the session's default thread_id.",
    )


def _event_payload(event: StreamEvent) -> dict[str, Any]:
    """Map ``StreamEvent`` → SSE event dict.

    ``EventSourceResponse`` accepts ``{event, data}`` dicts; ``data``
    must be a string, so we JSON-encode the payload here.
    """
    return {"event": event.kind, "data": json.dumps(event.payload, default=str)}


def _config_for(session: Session, thread_id: str | None) -> dict:
    """Build the LangGraph config for this request, honoring an optional override."""
    if thread_id and thread_id != session.thread_id:
        return {"configurable": {"thread_id": thread_id}}
    return session.config


def _has_idle_pending() -> bool:
    """True if any of the lead's idle queues has at least one item.

    Mirrors the ``GET /pending`` boolean. Used by ``/agent/tick`` to
    short-circuit when the frontend's poll race fires against a
    momentarily-empty queue — saves a wasted model call.
    """
    if cron_scheduler.get_scheduler().peek_queue_size() > 0:
        return True
    if background.get_runner().peek_completed_size() > 0:
        return True
    if message_bus.get_bus().peek_inbox("lead"):
        return True
    return False


async def _drive_stream(
    session: Session,
    inputs: Any,
    thread_id: str | None,
) -> AsyncIterator[dict]:
    """Run the agent's stream and yield SSE event dicts.

    LangGraph's ``stream`` is synchronous; we run it in the current
    coroutine since each iteration is bounded (a model turn at a time)
    and the SSE response will flush between yields. Errors are surfaced
    as in-band ``error`` events because the HTTP 200 has already been
    written by the time the agent runs.
    """
    try:
        stream = session.agent.stream(
            inputs,
            config=_config_for(session, thread_id),
            # Combined mode: ``messages`` streams AI text token-by-token,
            # ``updates`` carries the discrete tool_call / tool_result /
            # interrupt events. ``iter_events`` dedups so text isn't
            # re-emitted in the matching updates chunk.
            stream_mode=["messages", "updates"],
        )
        for event in iter_events(stream):
            yield _event_payload(event)
    except Exception as exc:  # noqa: BLE001
        yield {
            "event": "error",
            "data": json.dumps(
                {"message": f"{type(exc).__name__}: {exc}"}, default=str
            ),
        }
    # Sentinel so the browser can close cleanly.
    yield {"event": "end", "data": "{}"}


async def _end_only_stream() -> AsyncIterator[dict]:
    """SSE generator that emits exactly one ``end`` event.

    Used by ``/agent/tick`` when the lead's idle queues are empty —
    we still return a 200 SSE response (the frontend always expects
    that shape) but skip the wasted model call.
    """
    yield {"event": "end", "data": "{}"}


@router.post("/chat")
async def chat(body: ChatRequest, session: Session = Depends(get_session)):
    """Stream the agent's reply for one user turn as SSE."""
    inputs = {"messages": [HumanMessage(content=body.message)]}
    return EventSourceResponse(_drive_stream(session, inputs, body.thread_id))


@router.post("/chat/resume")
async def chat_resume(
    body: ResumeRequest, session: Session = Depends(get_session)
):
    """Resume a turn paused on a ``permission_required`` interrupt.

    The body's ``approve`` (and optional ``feedback``) are forwarded
    via ``Command(resume=...)`` to LangGraph. The graph re-executes the
    paused tool node from the start; ``PermissionMiddleware`` reads
    the resume value and either runs the tool or returns a denial
    ``ToolMessage``. From the SSE consumer's perspective, the resume
    stream looks just like a fresh ``/chat`` turn — the same kinds of
    events flow through, including a possible follow-up
    ``permission_required`` if a *second* destructive call shows up.
    """
    inputs = Command(
        resume={"approve": body.approve, "feedback": body.feedback or ""}
    )
    return EventSourceResponse(_drive_stream(session, inputs, body.thread_id))


@router.post("/agent/tick")
async def agent_tick(
    body: TickRequest, session: Session = Depends(get_session)
):
    """Run a turn against empty input so idle queues drain into the chat.

    Three middlewares (``cron_inject`` / ``background_inject`` /
    ``inbox_inject``) fire on ``before_model``. With a real user turn
    they drain whatever queued at the *start* of that turn. Without a
    user turn nothing fires — and that's the bug this endpoint fixes.

    Workflow:

    1. **Fast-path.** Check the same peek-helpers ``/pending`` reads.
       If everything is empty (the frontend's poll lost a race), emit
       only ``end`` and return — no model call.
    2. **Normal path.** ``agent.stream({"messages": []}, ...)``. The
       checkpointer loads the thread state, the empty messages update
       no-ops the merge, and the entry node runs. Middlewares inject
       their queued ``HumanMessage``s, the model node sees them, and
       the AI reply streams over SSE just like a normal ``/chat`` turn.

    Concurrency: SqliteSaver serializes per-thread writes, so a tick
    running concurrently with a real ``/chat`` is rare in practice
    (the frontend gates against ``isStreaming``) but safe.
    """
    if not _has_idle_pending():
        return EventSourceResponse(_end_only_stream())
    return EventSourceResponse(
        _drive_stream(session, {"messages": []}, body.thread_id)
    )
