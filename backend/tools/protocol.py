"""Protocol tools: shutdown, plan_request (chatter), plan_review.

Three lead-side tools and one teammate-side tool implement two
handshakes:

* **shutdown** — `request_shutdown(name)` sends a `shutdown_request` and
  registers a pending ``ProtocolState``. The teammate's runtime intercepts
  this in its mailbox-drain step, replies ``shutdown_response``, and
  exits its loop.

* **plan_approval** — initiated by the *teammate* via ``submit_plan``
  (which sends a ``plan_approval_request`` and parks the runtime).
  ``request_plan(name, task)`` is a *chat-level nudge* — it just sends a
  plain message asking the teammate to submit a plan. The actual gate
  lives in ``submit_plan`` + ``review_plan``.

The split between "ask" (`request_plan`) and "respond"
(`review_plan`) mirrors ``code.py`` exactly. Keeping them separate makes
the audit trail readable: every gate action shows up as its own message
in ``check_inbox``.
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import message_bus, protocol, teammate_runtime as runtime


# --- lead-side tools --------------------------------------------------------


@tool
def request_shutdown(teammate: str) -> str:
    """Ask a running teammate to shut down cleanly.

    Sends a ``shutdown_request`` and registers a ``shutdown`` protocol
    state. The teammate's runtime sees the message on its next mailbox
    drain, replies ``shutdown_response``, sets its ``stop_requested``
    flag, and exits its thread.

    Returns the request ID — useful for later cross-referencing in the
    ``check_inbox`` audit log.
    """
    rid = protocol.new_request_id()
    protocol.get_protocol().register(
        request_id=rid, type_="shutdown", sender="lead", target=teammate
    )
    message_bus.get_bus().send(
        "lead",
        teammate,
        "Shut down.",
        msg_type="shutdown_request",
        metadata={"request_id": rid},
    )
    return f"Sent shutdown request to {teammate} ({rid})"


@tool
def request_plan(teammate: str, task: str) -> str:
    """Ask a teammate (via chat) to submit a plan for a task.

    This is purely chatter — the *gate* itself is set up when the
    teammate calls ``submit_plan`` in response. We send a plain
    ``message`` here rather than open a protocol state because the
    teammate may decide the task is trivial enough to skip the
    plan-approval cycle.
    """
    message_bus.get_bus().send(
        "lead",
        teammate,
        f"Submit a plan for: {task}",
        msg_type="message",
    )
    return f"Asked {teammate} to submit a plan."


@tool
def review_plan(request_id: str, approve: bool, feedback: str = "") -> str:
    """Approve or reject a plan a teammate submitted via ``submit_plan``.

    ``request_id`` is the ID emitted by the teammate's
    ``plan_approval_request`` (visible in the lead's inbox or via
    ``check_inbox``). The teammate's runtime gate clears the moment we
    deliver the response, and the teammate sees an
    ``[Plan approved|rejected]`` user message on its next turn.

    Args:
        request_id: The ID from the teammate's plan request.
        approve: ``True`` to approve, ``False`` to reject.
        feedback: Optional free-text the teammate sees prefixed by the
            verdict.
    """
    p = protocol.get_protocol()
    state = p.get(request_id)
    if state is None:
        return f"Error: request {request_id} not found"
    if state.type != "plan_approval":
        return f"Error: request {request_id} is a {state.type} request, not plan_approval"

    target = state.sender  # the teammate who submitted
    body = feedback or ("Approved." if approve else "Rejected.")
    message_bus.get_bus().send(
        "lead",
        target,
        body,
        msg_type="plan_approval_response",
        metadata={"request_id": request_id, "approve": approve},
    )
    # The teammate's drain step also calls match_response, but updating
    # here as well makes ``review_plan`` immediately observable from the
    # lead's perspective (e.g. for a post-decision UI).
    p.match_response(
        "plan_approval_response", request_id, approve=approve, feedback=feedback
    )
    return f"Plan {request_id} {'approved' if approve else 'rejected'}."


# --- teammate-side tool -----------------------------------------------------


@tool
def submit_plan(plan: str) -> str:
    """Submit a plan to the lead and wait for approval before continuing.

    Use this when about to undertake non-trivial work. After this call
    your execution will pause until the lead replies with
    ``review_plan(approve=true)`` or ``review_plan(approve=false)``;
    the next message you'll see is ``[Plan approved|rejected] ...``.

    Args:
        plan: Step-by-step plan the lead can read and judge.
    """
    rt = runtime.current_runtime()
    if rt is None:
        # Called outside of a teammate thread. Should not happen unless
        # an agent imports this tool directly; we fail soft.
        return "Error: submit_plan can only be called by a running teammate."
    rid = rt.submit_plan_request(plan)
    return f"Plan submitted ({rid}). Pausing until lead responds."


# --- exports ----------------------------------------------------------------

PHASE7_LEAD_PROTOCOL_TOOLS = [request_shutdown, request_plan, review_plan]
TEAMMATE_PROTOCOL_TOOLS = [submit_plan]
