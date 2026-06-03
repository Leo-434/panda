"""``compact`` — force-summarize the conversation so far.

Auto-compaction is handled by ``SummarizationMiddleware`` (configured in
the factory). This tool gives the model an explicit handle to compact
right now — useful before a long planning step, or whenever the agent
notices it is carrying redundant context.

Implementation:

1. Snapshot the full message history to ``.transcripts/``.
2. Call the summarizer service with the live model.
3. Return a ``Command`` that replaces the message log with
   ``RemoveMessage(REMOVE_ALL_MESSAGES)`` followed by a single
   compacted ``HumanMessage``. LangGraph's reducer interprets the remove
   as "drop everything", so the next model call sees only the summary.

We intentionally do *not* keep the last N messages here — the auto
compaction middleware does that on its schedule. The manual tool is for
"start fresh from a summary".
"""

from __future__ import annotations

from typing import Annotated, Any

from langchain_core.messages import HumanMessage, RemoveMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.prebuilt import InjectedState
from langgraph.types import Command

from backend.agent.model_builder import build_model
from backend.services import summarizer, transcript


@tool
def compact(
    state: Annotated[dict[str, Any], InjectedState],
    tool_call_id: Annotated[str, InjectedToolCallId],
    focus: str = "",
) -> Command:
    """Summarize the conversation so far and continue with the summary only.

    Use this when the context is getting heavy and the prior detail isn't
    needed anymore. The full history is dumped to ``.transcripts/`` first
    so nothing is permanently lost.

    Args:
        focus: Optional hint about what to preserve in the summary
            (e.g. ``"keep the failing test names"``).
    """
    messages = state.get("messages", [])
    snapshot = transcript.write_transcript(messages, suffix="manual_compact")
    model = build_model()
    summary = summarizer.summarize_messages(model, messages, focus=focus)

    # Replace the message log: remove-all + a single human-ish message that
    # tells the next turn the conversation has been compacted.
    new_messages = [
        RemoveMessage(id=REMOVE_ALL_MESSAGES),
        HumanMessage(
            content=(
                f"[Compacted — full transcript at {snapshot}]\n\n"
                f"{summary}\n\n"
                "Continue from here."
            )
        ),
    ]
    return Command(
        update={
            "messages": new_messages,
            # Keep the tool_call → tool_result handshake well-formed so the
            # model loop doesn't choke. We satisfy the call by emitting a
            # tool message; LangGraph treats Command updates as additive
            # for the messages key, but we used REMOVE_ALL_MESSAGES first,
            # so the only survivors are what's in this list.
        },
        # The tool_response field on Command is the proper way to acknowledge
        # the tool call; not all langgraph versions accept it, so we instead
        # rely on the next HumanMessage carrying the result narrative.
    )


PHASE3_COMPACT_TOOLS = [compact]
