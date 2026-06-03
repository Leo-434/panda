"""Protocol review routes (Phase F5a).

The teammate-side ``submit_plan`` tool registers a ``plan_approval``
``ProtocolState`` and parks the teammate's runtime until the lead
responds. In the CLI flow the lead's model is what eventually calls
``review_plan`` to clear the gate. The web frontend wants to *bypass*
the lead and let a human approve directly.

These routes give the frontend a thin REST surface over
:mod:`backend.services.protocol` + :mod:`backend.services.message_bus`:

* ``GET /protocol`` — list pending requests (mostly for debugging /
  inspection; the F4 right rail polls ``/teammates`` which already
  surfaces them).
* ``POST /protocol/{request_id}/review`` — approve or reject a
  ``plan_approval`` request. Sends the bus reply *as if from the
  lead* and flips the ``ProtocolRegistry`` state — that's exactly
  what ``tools/protocol.py::review_plan`` does, just without the
  agent loop in the way.

We do **not** expose mutation for ``shutdown`` requests — the lead
already drives those through ``request_shutdown`` and the teammate's
runtime acks automatically. Adding a manual override would just
introduce a new race.

Phase F5b will add the *destructive-tool-call* HITL flow on top of
LangGraph's ``interrupt()`` + a ``/chat/resume`` endpoint. That's a
strictly separate code path from this module.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import message_bus, protocol

router = APIRouter()


class ReviewBody(BaseModel):
    """Body for ``POST /protocol/{request_id}/review``."""

    approve: bool = Field(..., description="True = approve, False = reject.")
    feedback: str = Field(
        default="",
        description="Optional free-text the teammate sees prefixed by the verdict.",
    )


@router.get("/protocol")
def list_pending() -> dict[str, Any]:
    """Every pending protocol state, regardless of type.

    Plan-approval entries are also exposed inside ``GET /teammates``;
    this endpoint is here for completeness + future inspection UIs.
    """
    states = protocol.get_protocol().list_pending()
    return {
        "pending": [
            {
                "request_id": s.request_id,
                "type": s.type,
                "sender": s.sender,
                "target": s.target,
                "status": s.status,
                "payload": s.payload,
                "feedback": s.feedback,
                "created_at": s.created_at,
            }
            for s in states
        ]
    }


@router.post("/protocol/{request_id}/review")
def review(request_id: str, body: ReviewBody) -> dict[str, Any]:
    """Approve or reject a teammate's submitted plan.

    Mirrors the *behavior* of ``tools/protocol.py::review_plan``:

    1. Validate that ``request_id`` exists and is a ``plan_approval``
       (``shutdown`` cannot be approved through here — that's the
       runtime's job).
    2. Send a ``plan_approval_response`` from ``"lead"`` to the
       teammate (so the existing ``TeammateRuntime._drain_mailbox``
       picks it up unmodified).
    3. Update the registry directly so a subsequent ``GET /protocol``
       / ``GET /teammates`` reflects the verdict immediately,
       independent of the teammate's drain loop.

    Returns the updated state.
    """
    p = protocol.get_protocol()
    state = p.get(request_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"request {request_id} not found")
    if state.type != "plan_approval":
        raise HTTPException(
            status_code=400,
            detail=(
                f"request {request_id} is a {state.type} request, "
                "not plan_approval; refuse to review through HTTP"
            ),
        )
    if state.status != "pending":
        # Don't surprise the user if they double-click. Idempotent
        # would be nice, but flipping an already-approved state to
        # rejected is dangerous; refuse.
        raise HTTPException(
            status_code=409,
            detail=f"request {request_id} is already {state.status}",
        )

    target = state.sender  # the teammate who submitted
    body_text = body.feedback or ("Approved." if body.approve else "Rejected.")
    message_bus.get_bus().send(
        "lead",
        target,
        body_text,
        msg_type="plan_approval_response",
        metadata={"request_id": request_id, "approve": body.approve},
    )
    updated = p.match_response(
        "plan_approval_response",
        request_id,
        approve=body.approve,
        feedback=body.feedback,
    )
    # ``match_response`` returns the updated state; if it returned
    # None somehow, fall back to a fresh ``get`` so the caller still
    # sees the latest snapshot.
    state = updated or p.get(request_id) or state
    return {
        "request_id": state.request_id,
        "type": state.type,
        "sender": state.sender,
        "target": state.target,
        "status": state.status,
        "feedback": state.feedback,
        "created_at": state.created_at,
    }


# A small re-export for tests that want to assert on the raw dataclass.
def _serialize_state(state: protocol.ProtocolState) -> dict[str, Any]:
    return asdict(state)
