"""Session state owned by a single user/CLI process.

A ``Session`` bundles:

* a compiled agent (built by ``backend.agent.factory``)
* a SQLite checkpointer (so history survives restart)
* a ``thread_id`` (LangGraph's conversation key)

The CLI creates one Session at startup; the FastAPI server (Phase 9) will
create one per browser session.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from backend.agent.factory import build_lead_agent
from backend.config import CHECKPOINT_DIR, ensure_runtime_dirs
from backend.middleware.permission import Confirmer


def _new_thread_id() -> str:
    """Conversation IDs are random UUID4s. CLI uses one per launch by default."""
    return uuid.uuid4().hex


@dataclass
class Session:
    """One conversation thread with persistent state."""

    thread_id: str
    agent: object  # compiled LangGraph
    checkpointer: SqliteSaver
    db_path: Path

    @property
    def config(self) -> dict:
        """The ``configurable`` dict every ``stream()`` / ``invoke()`` needs."""
        return {"configurable": {"thread_id": self.thread_id}}


def open_session(
    thread_id: str | None = None,
    db_filename: str = "agent.sqlite",
    confirmer: Confirmer | None = None,
) -> Session:
    """Open (or resume) a session backed by a SQLite checkpointer.

    Args:
        thread_id: Resume a previous conversation by passing its id; pass
            ``None`` (default) to start a fresh thread.
        db_filename: Where to store the SQLite file (under .checkpoints/).
        confirmer: Permission HITL callback. CLI passes a real terminal
            prompt; non-interactive callers can omit it.
    """
    ensure_runtime_dirs()
    db_path = CHECKPOINT_DIR / db_filename

    # SqliteSaver is a context manager in some versions and a regular object
    # in others; ``from_conn_string`` returns a context manager that we keep
    # alive for the whole process. We enter it manually so the caller doesn't
    # have to wrap their CLI in a ``with`` block.
    cm = SqliteSaver.from_conn_string(str(db_path))
    checkpointer = cm.__enter__()
    # Stash the context manager on the saver so the process exit handler can
    # close it cleanly (best-effort; SQLite doesn't strictly need it).
    checkpointer._cm = cm  # type: ignore[attr-defined]

    agent = build_lead_agent(checkpointer=checkpointer, confirmer=confirmer)

    return Session(
        thread_id=thread_id or _new_thread_id(),
        agent=agent,
        checkpointer=checkpointer,
        db_path=db_path,
    )
