"""Thread (conversation) catalog routes for the web frontend.

The chat panel needs four endpoints to feel like ChatGPT:

* ``GET /threads`` — sidebar list (latest activity first)
* ``GET /threads/{id}`` — one thread's metadata + full message history
* ``DELETE /threads/{id}`` — delete a conversation
* ``PATCH /threads/{id}`` — rename a conversation

The active session's ``thread_id`` is included in ``GET /info`` so a
new client knows which thread to highlight on first load.

All four routes go through :class:`backend.services.thread_store.ThreadStore`,
which sits on top of the SqliteSaver the agent loop already uses.
Mutation here doesn't touch the agent loop directly — DELETE is safe
even while the lead is mid-turn (the SqliteSaver tolerates concurrent
deletes; the next ``put`` simply re-creates the row).
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services import thread_store

router = APIRouter()


class RenameThreadBody(BaseModel):
    """Body for ``PATCH /threads/{id}``."""

    title: str = Field(..., min_length=1, description="New display title.")


@router.get("/threads")
def list_threads() -> dict[str, Any]:
    """All threads, most-recently-active first.

    The frontend groups them client-side ("Today / Yesterday / 7 days /
    Older") based on ``updated_at``. We return raw timestamps and let
    the client decide on locale-aware buckets.
    """
    summaries = thread_store.get_store().list_threads()
    return {"threads": [asdict(s) for s in summaries]}


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str) -> dict[str, Any]:
    """One thread including the full message history.

    404 when no checkpoint exists for ``thread_id``.
    """
    detail = thread_store.get_store().load_thread(thread_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"thread {thread_id} not found")
    return asdict(detail)


@router.delete("/threads/{thread_id}")
def delete_thread(thread_id: str) -> dict[str, Any]:
    """Permanently delete every checkpoint, write, and metadata row.

    Returns ``{"deleted": true|false}`` — false when the thread didn't
    exist. Idempotent.
    """
    deleted = thread_store.get_store().delete_thread(thread_id)
    return {"deleted": deleted, "thread_id": thread_id}


@router.patch("/threads/{thread_id}")
def rename_thread(thread_id: str, body: RenameThreadBody) -> dict[str, Any]:
    """Set or update the user-visible title.

    Whitespace is trimmed and titles >200 chars are silently truncated.
    """
    try:
        summary = thread_store.get_store().set_title(thread_id, body.title)
    except thread_store.ThreadNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return asdict(summary)
