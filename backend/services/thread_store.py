"""Thread (conversation) catalog backed by the SqliteSaver checkpointer.

LangGraph's ``SqliteSaver`` persists every conversation step under a
``thread_id``, but offers no "list all threads" view of its own. The
web frontend's left sidebar (Phase F2) needs that view, plus a place
to store user-friendly titles. This service is the bridge.

Design choices:

* **Raw SQL for catalog queries.** The ``checkpoints`` and ``writes``
  tables that ``SqliteSaver`` creates are stable enough that a short
  ``GROUP BY thread_id`` is the cheapest way to list threads.
* **A separate ``thread_meta`` table** for *our* metadata — title,
  created_at, updated_at. Created lazily on first use. This avoids
  monkey-patching SqliteSaver's blob format.
* **``SqliteSaver`` for message loading**, because deserializing the
  checkpoint blob requires LangChain's serializer. We open a
  short-lived saver for those calls so we don't fight FastAPI's
  long-lived one for write locks.
* **Service is read-mostly.** The only writes are ``set_title`` and
  ``delete_thread``; these are user-driven and rare. The CLI/web
  agent loop keeps writing through SqliteSaver as before.

The ``thread_id`` strings are opaque — anything LangGraph accepts.
The default for ``Session.thread_id`` is a 32-char hex UUID4 (see
``runtime/session._new_thread_id``).
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

from backend.config import CHECKPOINT_DIR


# --- public dataclasses ------------------------------------------------------


@dataclass
class ThreadSummary:
    """One entry in the threads list (sidebar item)."""

    thread_id: str
    title: str
    created_at: float
    updated_at: float
    message_count: int


@dataclass
class ThreadDetail(ThreadSummary):
    """A summary plus the full message list (frontend uses this when
    opening a thread)."""

    messages: list[dict[str, Any]]


# --- module-level constants --------------------------------------------------


# Default checkpoint filename, kept in sync with ``runtime.session.open_session``.
DEFAULT_DB = "agent.sqlite"

_TITLE_FALLBACK_LEN = 60  # first N chars of the first user message
_MAX_TITLE_LEN = 200       # absolute cap on user-set titles


_META_SCHEMA = """
CREATE TABLE IF NOT EXISTS thread_meta (
    thread_id TEXT PRIMARY KEY,
    title TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
)
"""


# --- service -----------------------------------------------------------------


class ThreadStore:
    """Read-mostly catalog over SqliteSaver's threads + our title metadata."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = Path(db_path) if db_path else (CHECKPOINT_DIR / DEFAULT_DB)
        # If the SqliteSaver hasn't been initialized yet (e.g. tests for
        # the API that don't open a Session first), the file may not
        # even exist. ``_connect`` handles that by creating an empty
        # one — every query will simply return zero rows.
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

    # --- connection helpers ---

    def _connect(self) -> sqlite3.Connection:
        """Open a short-lived sqlite3 connection.

        We use ``check_same_thread=False`` because FastAPI may dispatch
        the request on a different thread than the one that created
        the saver elsewhere — and we never share the connection across
        calls anyway.
        """
        conn = sqlite3.connect(self._db_path, check_same_thread=False)
        conn.execute(_META_SCHEMA)
        # Best-effort: ensure both upstream tables exist so queries
        # don't raise on a brand-new file. We do NOT attempt to
        # recreate SqliteSaver's full schema — that's its job. We just
        # need our queries to gracefully return empty.
        conn.execute(
            "CREATE TABLE IF NOT EXISTS checkpoints ("
            " thread_id TEXT NOT NULL,"
            " checkpoint_ns TEXT NOT NULL DEFAULT '',"
            " checkpoint_id TEXT NOT NULL,"
            " parent_checkpoint_id TEXT,"
            " type TEXT,"
            " checkpoint BLOB,"
            " metadata BLOB,"
            " PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)"
            ")"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS writes ("
            " thread_id TEXT NOT NULL,"
            " checkpoint_ns TEXT NOT NULL DEFAULT '',"
            " checkpoint_id TEXT NOT NULL,"
            " task_id TEXT NOT NULL,"
            " idx INTEGER NOT NULL,"
            " channel TEXT NOT NULL,"
            " type TEXT,"
            " value BLOB,"
            " PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)"
            ")"
        )
        conn.commit()
        return conn

    @contextlib.contextmanager
    def _saver(self):
        """Open a short-lived ``SqliteSaver`` for message deserialization."""
        with SqliteSaver.from_conn_string(str(self._db_path)) as saver:
            yield saver

    # --- catalog queries ---

    def list_threads(self) -> list[ThreadSummary]:
        """Return all threads, most-recently-active first.

        For each thread, we read the *latest* checkpoint (cheap MAX on
        an indexed column) and join against ``thread_meta``. The latest
        checkpoint is also the one we deserialize to compute title (if
        no override exists) and message_count.
        """
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT c.thread_id,
                       MIN(c.checkpoint_id) AS first_id,
                       MAX(c.checkpoint_id) AS last_id,
                       m.title,
                       m.created_at,
                       m.updated_at
                FROM checkpoints c
                LEFT JOIN thread_meta m ON c.thread_id = m.thread_id
                GROUP BY c.thread_id
                """
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return []

        out: list[ThreadSummary] = []
        # Reading message lists requires the saver. One open is enough
        # for the whole batch.
        with self._saver() as saver:
            for thread_id, first_id, last_id, title_override, ca, ua in rows:
                tup = saver.get_tuple(
                    {
                        "configurable": {
                            "thread_id": thread_id,
                            "checkpoint_ns": "",
                        }
                    }
                )
                if tup is None:
                    # Edge case: row in checkpoints but get_tuple returned
                    # nothing (deleted between our two reads). Skip.
                    continue
                messages = _extract_messages(tup.checkpoint)
                title = title_override or _derive_title(messages, thread_id)
                ts_latest = _ts_seconds(tup.checkpoint.get("ts"))
                # ``first_id`` lets us approximate created_at when the
                # user has never set a title (and thus has no
                # thread_meta row). We do another fetch to read the
                # earliest checkpoint's ts for correctness.
                created = ca or _earliest_ts(saver, thread_id) or ts_latest
                updated = ua or ts_latest
                out.append(
                    ThreadSummary(
                        thread_id=thread_id,
                        title=title,
                        created_at=created,
                        updated_at=updated,
                        message_count=len(messages),
                    )
                )
        out.sort(key=lambda t: t.updated_at, reverse=True)
        return out

    def load_thread(self, thread_id: str) -> ThreadDetail | None:
        """Return the full thread including serialized messages.

        ``None`` if the thread doesn't exist (no checkpoint rows).
        """
        with self._saver() as saver:
            tup = saver.get_tuple(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": "",
                    }
                }
            )
            if tup is None:
                return None
            messages = _extract_messages(tup.checkpoint)
            ts_latest = _ts_seconds(tup.checkpoint.get("ts"))
            ts_earliest = _earliest_ts(saver, thread_id) or ts_latest

        # title / created_at / updated_at from thread_meta if present
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT title, created_at, updated_at FROM thread_meta"
                " WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
        finally:
            conn.close()

        title_override, ca, ua = row if row else (None, None, None)
        title = title_override or _derive_title(messages, thread_id)

        return ThreadDetail(
            thread_id=thread_id,
            title=title,
            created_at=ca or ts_earliest,
            updated_at=ua or ts_latest,
            message_count=len(messages),
            messages=[_serialize_message(m) for m in messages],
        )

    # --- mutations ---

    def set_title(self, thread_id: str, title: str) -> ThreadSummary:
        """Set or update the user-visible title for a thread.

        Raises ``ValueError`` on empty title. Implicitly creates a
        ``thread_meta`` row if one didn't exist. Trims overlong
        titles rather than rejecting — the frontend only cares about
        a sane display length.
        """
        clean = title.strip()
        if not clean:
            raise ValueError("title cannot be empty")
        if len(clean) > _MAX_TITLE_LEN:
            clean = clean[:_MAX_TITLE_LEN]

        if not self._thread_exists(thread_id):
            raise ThreadNotFoundError(thread_id)

        now = time.time()
        conn = self._connect()
        try:
            # UPSERT: on first call we also seed created_at to "now"
            # (the frontend doesn't need millisecond accuracy here).
            conn.execute(
                """
                INSERT INTO thread_meta(thread_id, title, created_at, updated_at)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                    title = excluded.title,
                    updated_at = excluded.updated_at
                """,
                (thread_id, clean, now, now),
            )
            conn.commit()
        finally:
            conn.close()
        # Re-query to return a fresh summary.
        for s in self.list_threads():
            if s.thread_id == thread_id:
                return s
        # Should not happen — the row exists. Fall through with a
        # synthesized summary.
        return ThreadSummary(
            thread_id=thread_id,
            title=clean,
            created_at=now,
            updated_at=now,
            message_count=0,
        )

    def delete_thread(self, thread_id: str) -> bool:
        """Remove every checkpoint, write, and metadata row for the thread.

        Returns ``True`` if anything was deleted, ``False`` if the
        thread didn't exist. We don't raise on missing — DELETE is
        idempotent from the user's POV.
        """
        conn = self._connect()
        try:
            cur = conn.execute(
                "DELETE FROM checkpoints WHERE thread_id = ?", (thread_id,)
            )
            checkpoints_deleted = cur.rowcount
            conn.execute(
                "DELETE FROM writes WHERE thread_id = ?", (thread_id,)
            )
            conn.execute(
                "DELETE FROM thread_meta WHERE thread_id = ?", (thread_id,)
            )
            conn.commit()
            return checkpoints_deleted > 0
        finally:
            conn.close()

    # --- helpers ---

    def _thread_exists(self, thread_id: str) -> bool:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM checkpoints WHERE thread_id = ? LIMIT 1",
                (thread_id,),
            ).fetchone()
            return row is not None
        finally:
            conn.close()


# --- module-level helpers ----------------------------------------------------


class ThreadNotFoundError(LookupError):
    """Raised when a thread id has no checkpoint rows."""


def _extract_messages(checkpoint: dict[str, Any]) -> list[Any]:
    """Pull the ``messages`` channel out of a deserialized checkpoint."""
    cv = checkpoint.get("channel_values") or {}
    msgs = cv.get("messages") or []
    return list(msgs)


def _derive_title(messages: list[Any], thread_id: str) -> str:
    """Generate a fallback title from the first user message.

    Falls back to the (truncated) thread id when no user message exists
    yet — the agent loop sometimes seeds a thread with a system or AI
    message during testing.
    """
    for m in messages:
        if getattr(m, "type", None) == "human":
            content = getattr(m, "content", "")
            text = content if isinstance(content, str) else str(content)
            text = text.strip().splitlines()[0] if text.strip() else ""
            if text:
                return text[:_TITLE_FALLBACK_LEN]
    return f"Thread {thread_id[:8]}"


def _ts_seconds(ts: str | None) -> float:
    """Parse SqliteSaver's ISO timestamp into a float."""
    if not ts:
        return time.time()
    try:
        # ``checkpoint.ts`` looks like ``2026-06-01T12:34:56.789012+00:00``.
        return datetime.fromisoformat(ts).timestamp()
    except (TypeError, ValueError):
        return time.time()


def _earliest_ts(saver: SqliteSaver, thread_id: str) -> float | None:
    """Walk back through ``saver.list`` to find the oldest checkpoint's ts.

    For long threads this is O(N) in checkpoint count but happens once
    per ``list_threads`` row; deserializing each blob is the
    expensive part, not iterating the list. Returns ``None`` if no
    checkpoints found (shouldn't happen in practice).
    """
    earliest: float | None = None
    for tup in saver.list({"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}):
        ts = _ts_seconds(tup.checkpoint.get("ts"))
        if earliest is None or ts < earliest:
            earliest = ts
    return earliest


def _serialize_message(message: Any) -> dict[str, Any]:
    """Render a LangChain message into a JSON-friendly dict.

    Mirrors the shape ``runtime/streaming.py`` uses for SSE events so
    the frontend can reuse one renderer for both the live stream and
    historical loads. ``id`` is included when LangChain assigned one
    (it does for all standard messages); the React message list uses
    it as a stable key.
    """
    content = getattr(message, "content", "")
    if isinstance(content, list):
        # Multi-block content (Anthropic-style): flatten text blocks.
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                parts.append(str(block.get("text", json.dumps(block, default=str))))
            else:
                parts.append(str(block))
        text = "".join(parts)
    else:
        text = str(content) if content is not None else ""

    out: dict[str, Any] = {
        "id": getattr(message, "id", None),
        "type": getattr(message, "type", message.__class__.__name__.lower()),
        "content": text,
    }
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        out["tool_calls"] = [
            {
                "id": tc.get("id") if isinstance(tc, dict) else getattr(tc, "id", None),
                "name": tc.get("name") if isinstance(tc, dict) else getattr(tc, "name", ""),
                "args": tc.get("args") if isinstance(tc, dict) else getattr(tc, "args", {}),
            }
            for tc in tool_calls
        ]
    tool_call_id = getattr(message, "tool_call_id", None)
    if tool_call_id:
        out["tool_call_id"] = tool_call_id
    name = getattr(message, "name", None)
    if name:
        out["name"] = name
    return out


# --- module-level singleton --------------------------------------------------


_store: ThreadStore | None = None


def get_store() -> ThreadStore:
    """Return the process-wide ``ThreadStore`` (lazy)."""
    global _store
    if _store is None:
        _store = ThreadStore()
    return _store


def reset_store() -> None:
    """Test helper: drop the singleton."""
    global _store
    _store = None
