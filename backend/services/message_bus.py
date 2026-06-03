"""File-backed message bus for inter-agent communication.

The bus is **append-only JSONL** — one file per recipient under
``.mailboxes/<name>.jsonl``, one JSON object per line. This shape gives
us three properties that matter for a multi-agent system:

1. **Trivial concurrency.** Append is atomic on the platforms we care
   about; reads happen behind a per-mailbox lock to avoid drain races.
2. **Inspectable on disk.** During development, ``cat .mailboxes/lead.jsonl``
   answers "what did the teammate say?" without the agent loop running.
3. **Decoupled lifecycles.** The lead can send to a teammate that has
   not yet started — the message just queues until the teammate's
   runtime drains its mailbox.

Mirrors ``code.py``'s ``MessageBus``, with the read/clear semantics
preserved: ``read_inbox`` returns everything queued and clears the file.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from backend.config import MAILBOX_DIR


def _path(agent: str, mailbox_dir: Path | None = None) -> Path:
    base = mailbox_dir or MAILBOX_DIR
    return base / f"{agent}.jsonl"


class MessageBus:
    """Process-local mailbox manager. Safe to call from multiple threads."""

    def __init__(self, mailbox_dir: Path | None = None) -> None:
        self._dir: Path = mailbox_dir or MAILBOX_DIR
        # One lock per mailbox keeps drains atomic. ``_locks`` itself is
        # guarded by ``_locks_guard`` because we lazily create per-name
        # locks on first reference.
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # --- internal ---

    def _lock_for(self, agent: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._locks.get(agent)
            if lock is None:
                lock = threading.Lock()
                self._locks[agent] = lock
            return lock

    # --- public ---

    def send(
        self,
        from_agent: str,
        to_agent: str,
        content: str,
        msg_type: str = "message",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append a message to ``to_agent``'s mailbox. Returns the message dict.

        ``msg_type`` is a free string. The protocol layer relies on three
        special values: ``shutdown_request``, ``shutdown_response``,
        ``plan_approval_request``, ``plan_approval_response``. All other
        values are user-facing chatter.
        """
        message = {
            "from": from_agent,
            "to": to_agent,
            "type": msg_type,
            "content": content,
            "metadata": metadata or {},
            "ts": time.time(),
        }
        target = _path(to_agent, self._dir)
        with self._lock_for(to_agent):
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as f:
                f.write(json.dumps(message, ensure_ascii=False) + "\n")
        return message

    def read_inbox(self, agent: str) -> list[dict[str, Any]]:
        """Return every queued message for ``agent`` and clear the mailbox.

        We delete the file on drain rather than truncating in place so a
        reader that crashes mid-drain doesn't lose half a mailbox.
        """
        target = _path(agent, self._dir)
        with self._lock_for(agent):
            if not target.exists():
                return []
            try:
                lines = target.read_text(encoding="utf-8").splitlines()
            except OSError:
                return []
            try:
                target.unlink()
            except OSError:
                pass
        out: list[dict[str, Any]] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out

    def peek_inbox(self, agent: str) -> list[dict[str, Any]]:
        """Return queued messages without draining. Useful for tests."""
        target = _path(agent, self._dir)
        with self._lock_for(agent):
            if not target.exists():
                return []
            try:
                lines = target.read_text(encoding="utf-8").splitlines()
            except OSError:
                return []
        out: list[dict[str, Any]] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out


# --- module-level singleton --------------------------------------------------

_bus: MessageBus | None = None
_singleton_lock = threading.Lock()


def get_bus() -> MessageBus:
    """Return the process-wide ``MessageBus`` (lazy)."""
    global _bus
    with _singleton_lock:
        if _bus is None:
            _bus = MessageBus()
        return _bus


def reset_bus() -> None:
    """Test helper: drop the singleton."""
    global _bus
    with _singleton_lock:
        _bus = None
