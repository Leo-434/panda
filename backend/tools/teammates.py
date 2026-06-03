"""Lead-side communication tools: spawn / send / inbox.

These let the lead drive the multi-agent layer. The actual coordination
machinery lives in :mod:`backend.services.message_bus` and
:mod:`backend.services.teammate_runtime`; these tools translate
exceptions into agent-friendly strings and offer a small bit of
formatting.

Teammate-internal communication tools (``send_message``, used to talk
back to the lead) are exported separately as ``TEAMMATE_COMM_TOOLS`` so
the teammate factory profile can pick them up without dragging
``spawn_teammate`` along (teammates do not spawn other teammates).
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import message_bus, teammate_runtime as runtime


# --- lead tools -------------------------------------------------------------


@tool
def spawn_teammate(name: str, role: str, prompt: str) -> str:
    """Start an autonomous teammate in its own background thread.

    The teammate runs until either:

    * The lead calls ``request_shutdown(name)``, or
    * It goes idle for ~60 s with no inbox messages and no claimable
      tasks (the runtime auto-stops to free the thread).

    Args:
        name: Short identifier (e.g. ``"alice"``). Must be unique among
            currently-active teammates.
        role: One-line description used in the teammate's system prompt
            (e.g. ``"docs reviewer"``).
        prompt: The opening user message the teammate sees. Be specific —
            include any context, files, and acceptance criteria you'd
            give a human teammate.
    """
    try:
        rt = runtime.spawn(name=name, role=role, prompt=prompt)
    except ValueError as e:
        return f"Error: {e}"
    return f"Teammate {rt.name!r} started (role: {rt.role}). Use check_inbox to see its messages."


@tool
def send_message(to: str, content: str) -> str:
    """Send a chat message to a teammate or to the lead.

    From the lead, ``to`` is the teammate's name. From a teammate (where
    this tool also appears), ``to`` is typically ``"lead"``.

    Use this for routine guidance, follow-up questions, or progress
    nudges. For protocol gates (shutdown / plan approval), use the
    dedicated tools — they go through ``ProtocolRegistry`` so requests
    can be tracked.
    """
    sender = _current_sender()
    message_bus.get_bus().send(sender, to, content, msg_type="message")
    return f"Sent to {to}"


@tool
def check_inbox() -> str:
    """Drain the lead's inbox and return a summary.

    Each line includes sender, message type, the request_id when one is
    present (so the lead can call ``review_plan`` with it), and the
    content.

    Note: the ``InboxInjectMiddleware`` already drains the lead's inbox
    automatically before each model call. ``check_inbox`` is mostly
    useful when the lead wants to confirm there is nothing pending
    before doing work that depends on it.
    """
    bus = message_bus.get_bus()
    msgs = bus.read_inbox("lead")
    if not msgs:
        return "(inbox empty)"
    lines = []
    for m in msgs:
        meta = m.get("metadata") or {}
        req_id = meta.get("request_id", "")
        tag = f" [{m.get('type', 'message')}{f' req:{req_id}' if req_id else ''}]"
        lines.append(f"  from {m.get('from', '?')}{tag}: {str(m.get('content', ''))[:200]}")
    return "\n".join(lines)


# --- helpers ----------------------------------------------------------------


def _current_sender() -> str:
    """Best-effort: the active teammate's name, or ``"lead"``.

    ``send_message`` is shared between lead and teammate. We use the
    teammate runtime's contextvar to figure out which side is calling.
    """
    rt = runtime.current_runtime()
    return rt.name if rt is not None else "lead"


# --- exports ----------------------------------------------------------------

# Lead has the full surface (spawn + send + inbox).
PHASE7_LEAD_COMM_TOOLS = [spawn_teammate, send_message, check_inbox]

# Teammates only get send_message — they don't spawn or check the lead's
# inbox (their own inbox is drained by the runtime loop, not a tool).
TEAMMATE_COMM_TOOLS = [send_message]
