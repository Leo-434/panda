"""``GET /pending`` — lightweight read of the lead's idle queues.

The frontend's ``useAgentTick`` hook polls this endpoint every 5 s.
When any of the three counts is non-zero — and no chat turn or
permission dialog is in flight — the hook fires ``POST /agent/tick``
to drain the queue into a real model turn so cron / background-task /
teammate messages surface as a proper AI response.

The endpoint is read-only: it never drains a queue. All three
underlying services expose a matching ``peek_*`` for this exact use
case (``cron_scheduler.peek_queue_size``,
``background.peek_completed_size``, ``message_bus.peek_inbox``).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.services import background, cron_scheduler, message_bus

router = APIRouter()


@router.get("/pending")
def get_pending() -> dict[str, Any]:
    """Counts of idle-queued items waiting on the lead.

    Returns:
        ``{"cron_queued": int, "bg_completed": int,
        "inbox_messages": int, "has_pending": bool}``.

        * ``cron_queued`` — fired cron jobs not yet seen by the lead.
        * ``bg_completed`` — finished background tasks not yet seen.
        * ``inbox_messages`` — messages in the ``"lead"`` mailbox
          (typically replies from teammates).
        * ``has_pending`` — convenience boolean (any of the three > 0).
    """
    cron_queued = cron_scheduler.get_scheduler().peek_queue_size()
    bg_completed = background.get_runner().peek_completed_size()
    inbox_messages = len(message_bus.get_bus().peek_inbox("lead"))

    has_pending = bool(cron_queued or bg_completed or inbox_messages)

    return {
        "cron_queued": cron_queued,
        "bg_completed": bg_completed,
        "inbox_messages": inbox_messages,
        "has_pending": has_pending,
    }
