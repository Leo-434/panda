"""Stream-event normalization.

LangGraph streams in several modes; we use two together —
``stream_mode=["messages", "updates"]`` — so the agent's reply
arrives **token-by-token** (messages mode) while tool calls,
tool results and interrupts come as discrete events (updates mode).
The CLI and the FastAPI SSE consumer both speak the same
``StreamEvent`` shape so adding a new event kind only changes
this file.

LangGraph yields each chunk as one of two shapes:

* **Combined mode**: a tuple ``(mode_name, payload)`` where
  ``mode_name ∈ {"messages", "updates"}``.
  * ``messages`` payload is ``(AIMessageChunk, metadata)``.
  * ``updates`` payload is ``{node_name: {messages: [...]}}`` or
    ``{"__interrupt__": (Interrupt, ...)}``.
* **Single mode (legacy)**: a plain ``dict`` shaped like a
  single-mode ``updates`` chunk. Tests that pre-date the combined
  mode use this form, so we keep handling it for backward
  compatibility.

Dedup: when both modes are active, the model's text **streams** via
``messages`` and **also** appears as a complete AIMessage in the
matching ``updates`` chunk. We track that with a local flag and
suppress text emission from the ``updates`` branch once we've
seen any ``messages`` chunk in the same iter — otherwise every
sentence shows up twice in the chat.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Literal

EventKind = Literal["text", "tool_call", "tool_result", "error", "permission_required"]


@dataclass
class StreamEvent:
    kind: EventKind
    payload: dict[str, Any]

    def __str__(self) -> str:  # pragma: no cover - debug aid
        return f"<{self.kind} {self.payload!r}>"


def _message_kind(message: Any) -> str:
    """Best-effort: derive a lowercase ``type`` from a LangChain message-like obj.

    LangChain's ``AIMessage.type`` is ``"ai"`` (lowercase) but
    ``AIMessageChunk.type`` is the class name (``"AIMessageChunk"``).
    Normalizing to lowercase keeps the comparison sites simple.
    """
    raw = getattr(message, "type", None) or message.__class__.__name__
    return str(raw).lower()


def _stringify(content: Any) -> str:
    """Coerce LangChain message ``content`` (str | list[block]) to a string."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                if "text" in block:
                    parts.append(str(block["text"]))
                else:
                    parts.append(str(block))
            else:
                parts.append(str(block))
        return "".join(parts)
    return str(content)


def _interrupt_event(interrupt_obj: Any) -> StreamEvent:
    """Convert a LangGraph ``Interrupt`` into a ``permission_required`` event."""
    value = getattr(interrupt_obj, "value", None)
    interrupt_id = getattr(interrupt_obj, "id", None)
    if isinstance(value, dict):
        payload = dict(value)
    else:
        payload = {"detail": str(value)}
    payload["interrupt_id"] = interrupt_id
    return StreamEvent(kind="permission_required", payload=payload)


# --- per-mode event extractors ---------------------------------------------


def _events_from_message_chunk(payload: Any) -> Iterable[StreamEvent]:
    """Pull token-level text deltas out of a ``messages``-mode chunk.

    LangGraph wraps the chunk as ``(AIMessageChunk, metadata)``. We
    emit one ``text`` event per non-empty delta. Tool-call streaming
    via ``tool_call_chunks`` is intentionally ignored: the matching
    ``updates`` chunk delivers the complete tool call once the model
    finishes its message, and the partial chunks during streaming are
    fragile (e.g. JSON args mid-stream).
    """
    if not isinstance(payload, tuple) or len(payload) < 1:
        return
    msg = payload[0]
    # Only AI messages carry partial content. Tool messages aren't
    # streamed — they show up complete in the ``updates`` chunk.
    kind = _message_kind(msg)
    if kind not in ("ai", "aimessagechunk", "aimessage"):
        return
    text = _stringify(getattr(msg, "content", ""))
    if text:
        yield StreamEvent(kind="text", payload={"text": text})


def _events_from_updates(payload: dict, *, skip_text: bool) -> Iterable[StreamEvent]:
    """Pull tool / interrupt events out of an ``updates``-mode chunk.

    ``skip_text=True`` is the dedup guard: when ``messages`` mode has
    already streamed the assistant's text token-by-token, the matching
    AI message in this chunk would re-emit the same content — we drop
    it and keep only the tool-call entries.
    """
    for node_name, node_state in payload.items():
        if node_name == "__interrupt__":
            for interrupt_obj in node_state or ():
                yield _interrupt_event(interrupt_obj)
            continue
        if not isinstance(node_state, dict):
            continue
        for message in node_state.get("messages") or []:
            yield from _message_to_events(message, skip_text=skip_text)


def _message_to_events(message: Any, *, skip_text: bool) -> Iterable[StreamEvent]:
    """Convert one full message in an ``updates`` chunk into events."""
    kind = _message_kind(message)

    # Tool results come back on ToolMessage objects.
    if kind in ("tool", "toolmessage"):
        yield StreamEvent(
            kind="tool_result",
            payload={
                "name": getattr(message, "name", "tool"),
                "tool_call_id": getattr(message, "tool_call_id", None),
                "content": _stringify(message.content),
            },
        )
        return

    # User-side / system-side messages aren't surfaced.
    if kind in ("human", "humanmessage", "system", "systemmessage"):
        return

    # AI message: text and/or tool_calls.
    if not skip_text:
        text = _stringify(getattr(message, "content", ""))
        if text.strip():
            yield StreamEvent(kind="text", payload={"text": text})

    tool_calls = getattr(message, "tool_calls", None) or []
    for call in tool_calls:
        name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "tool")
        args = call.get("args") if isinstance(call, dict) else getattr(call, "args", {})
        tool_call_id = (
            call.get("id") if isinstance(call, dict) else getattr(call, "id", None)
        )
        yield StreamEvent(
            kind="tool_call",
            payload={"name": name, "args": args, "tool_call_id": tool_call_id},
        )


# --- public adapter ---------------------------------------------------------


def iter_events(stream: Iterable[Any]) -> Iterator[StreamEvent]:
    """Yield ``StreamEvent`` from a LangGraph stream.

    Accepts both:

    * Combined-mode chunks (tuples) — text streams via the ``messages``
      branch; tool / interrupt events come from the ``updates`` branch
      with text suppressed to avoid duplication.
    * Legacy dict chunks (single-mode ``updates``) — full original
      behavior, including text emission. Existing tests rely on this.
    """
    text_already_streamed = False

    for chunk in stream:
        # Combined stream_mode → ``(mode, payload)`` tuples.
        if isinstance(chunk, tuple) and len(chunk) == 2:
            mode, payload = chunk
            if mode == "messages":
                text_already_streamed = True
                yield from _events_from_message_chunk(payload)
            elif mode == "updates" and isinstance(payload, dict):
                yield from _events_from_updates(
                    payload, skip_text=text_already_streamed
                )
            # Other modes (values, debug, ...) silently ignored.
            continue

        # Legacy single-mode chunk (a plain ``updates`` dict).
        if isinstance(chunk, dict):
            yield from _events_from_updates(chunk, skip_text=False)
