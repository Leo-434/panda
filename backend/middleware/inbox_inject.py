"""Inject the lead's mailbox into the conversation before each model call.

Teammates send messages to the lead asynchronously — chat replies,
plan submissions, shutdown acknowledgements, results. The lead can call
``check_inbox`` to drain its mailbox manually, but that requires the
model to *think* about checking, which is brittle. This middleware
drains automatically before every model call, so anything the teammate
said is part of the lead's context on the very next turn.

Protocol responses are special-cased:

* ``shutdown_response`` and ``plan_approval_response`` carry a
  ``request_id``; we route them through ``ProtocolRegistry.match_response``
  here so the registry stays consistent regardless of whether the
  teammate or the middleware is the first to see them.
* All messages — protocol or chat — also land in the conversation as
  ``[Inbox from <sender>] ...`` user messages so the model can reason
  about them.
"""

from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware, AgentState
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from backend.services import message_bus, protocol


class InboxInjectMiddleware(AgentMiddleware):
    """Drain the lead's mailbox into messages before every model call."""

    def before_model(
        self,
        state: AgentState,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        bus = message_bus.get_bus()
        proto = protocol.get_protocol()
        msgs = bus.read_inbox("lead")
        if not msgs:
            return None

        injected: list = []
        for m in msgs:
            mtype = m.get("type", "message")
            meta = m.get("metadata") or {}
            req_id = meta.get("request_id", "")

            # Route protocol responses so ProtocolRegistry stays in sync.
            if mtype.endswith("_response") and req_id:
                approve = bool(meta.get("approve", False))
                feedback = m.get("content", "")
                proto.match_response(mtype, req_id, approve=approve, feedback=feedback)

            sender = m.get("from", "?")
            tag = mtype if mtype != "message" else "msg"
            req_suffix = f" req:{req_id}" if req_id else ""
            injected.append(
                HumanMessage(
                    content=(
                        f"[Inbox from {sender}] [{tag}{req_suffix}] "
                        f"{m.get('content', '')}"
                    )
                )
            )
        return {"messages": injected}
