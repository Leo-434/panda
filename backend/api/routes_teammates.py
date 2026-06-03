"""``GET /teammates`` — inspect currently-running teammate runtimes.

Mirrors the ``Active teammates`` system-prompt section the agent sees
on every turn. The agent already exposes spawn / shutdown via tools
(and via its own permission gates), so this route is read-only.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter

from backend.services import protocol, teammate_runtime

router = APIRouter()


def _serialize_runtime(rt: teammate_runtime.TeammateRuntime) -> dict[str, Any]:
    return {
        "name": rt.name,
        "role": rt.role,
        "alive": rt.is_alive(),
        "stop_requested": rt.stop_requested,
        "waiting_plan_request_id": rt.waiting_plan_request_id,
        "started_at": rt.started_at,
        "uptime_seconds": (
            (rt.finished_at or time.time()) - rt.started_at
        ),
        "finished_at": rt.finished_at,
    }


def _serialize_protocol_state(state: protocol.ProtocolState) -> dict[str, Any]:
    return {
        "request_id": state.request_id,
        "type": state.type,
        "sender": state.sender,
        "target": state.target,
        "status": state.status,
        "payload_preview": state.payload[:200],
        "feedback": state.feedback,
        "created_at": state.created_at,
    }


@router.get("/teammates")
def list_teammates() -> dict[str, Any]:
    """All teammates the lead has spawned that are still tracked.

    Also includes the current pending protocol requests so a UI can
    show "alice is waiting on plan req_NNNNNN" without a second
    round-trip.
    """
    actives = teammate_runtime.list_active()
    pending = [
        _serialize_protocol_state(s)
        for s in protocol.get_protocol().list_pending()
        if s.status == "pending"
    ]
    return {
        "teammates": [_serialize_runtime(rt) for rt in actives],
        "pending_protocol": pending,
    }
