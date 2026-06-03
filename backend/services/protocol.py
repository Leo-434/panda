"""Protocol state machine for shutdown + plan_approval handshakes.

Two handshakes use this layer in Phase 7:

* **shutdown** — lead asks a teammate to stop. The teammate replies
  ``shutdown_response`` and exits its loop. The pending request goes
  ``pending → approved`` (teammates always approve their own shutdown).

* **plan_approval** — teammate submits a plan; lead reviews and either
  approves or rejects. The pending request goes
  ``pending → approved | rejected`` based on the lead's response.

Each request gets a fresh ``request_id`` (``req_NNNNNN``); responses
carry that ID in their ``metadata`` so a stale reply from a previous
request never accidentally completes a fresh one.

Why split this out from ``message_bus.py``? Because the bus is content-
neutral — it just moves bytes. The protocol layer interprets specific
``msg_type`` values and tracks the request lifecycle. Splitting them
makes the bus reusable for ad-hoc chat that has no protocol semantics.
"""

from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field
from typing import Literal

ProtocolType = Literal["shutdown", "plan_approval"]
ProtocolStatus = Literal["pending", "approved", "rejected"]


@dataclass
class ProtocolState:
    """One in-flight protocol request."""

    request_id: str
    type: ProtocolType
    sender: str
    target: str
    status: ProtocolStatus = "pending"
    payload: str = ""
    feedback: str = ""
    created_at: float = field(default_factory=time.time)


# --- registry ----------------------------------------------------------------


class ProtocolRegistry:
    """Process-local map of ``request_id → ProtocolState``."""

    def __init__(self) -> None:
        self._pending: dict[str, ProtocolState] = {}
        self._lock = threading.Lock()

    def register(
        self,
        request_id: str,
        type_: ProtocolType,
        sender: str,
        target: str,
        payload: str = "",
    ) -> ProtocolState:
        state = ProtocolState(
            request_id=request_id,
            type=type_,
            sender=sender,
            target=target,
            status="pending",
            payload=payload,
        )
        with self._lock:
            self._pending[request_id] = state
        return state

    def get(self, request_id: str) -> ProtocolState | None:
        with self._lock:
            return self._pending.get(request_id)

    def list_pending(self, type_: ProtocolType | None = None) -> list[ProtocolState]:
        with self._lock:
            states = list(self._pending.values())
        if type_ is None:
            return states
        return [s for s in states if s.type == type_]

    def match_response(
        self,
        response_type: str,
        request_id: str,
        approve: bool,
        feedback: str = "",
    ) -> ProtocolState | None:
        """Flip a pending request to approved/rejected if the response matches.

        ``response_type`` is the ``msg_type`` of the bus message — we
        check it ends in ``_response`` and matches the registered
        request type. Mismatched types are ignored (security boundary:
        a stray ``plan_approval_response`` cannot accidentally approve
        a ``shutdown`` request).

        Returns the updated state, or ``None`` if no match.
        """
        with self._lock:
            state = self._pending.get(request_id)
            if state is None:
                return None
            if state.type == "shutdown" and response_type != "shutdown_response":
                return None
            if state.type == "plan_approval" and response_type != "plan_approval_response":
                return None
            state.status = "approved" if approve else "rejected"
            state.feedback = feedback
            return state

    def remove(self, request_id: str) -> ProtocolState | None:
        with self._lock:
            return self._pending.pop(request_id, None)

    def reset(self) -> None:
        """Test helper."""
        with self._lock:
            self._pending.clear()


def new_request_id() -> str:
    """Random 6-digit request ID. Collisions are vanishingly unlikely
    given how few requests live concurrently."""
    return f"req_{random.randint(0, 999999):06d}"


# --- module-level singleton --------------------------------------------------

_registry: ProtocolRegistry | None = None
_singleton_lock = threading.Lock()


def get_protocol() -> ProtocolRegistry:
    """Return the process-wide ``ProtocolRegistry`` (lazy)."""
    global _registry
    with _singleton_lock:
        if _registry is None:
            _registry = ProtocolRegistry()
        return _registry


def reset_protocol() -> None:
    """Test helper: drop the singleton."""
    global _registry
    with _singleton_lock:
        _registry = None
