"""``GET /tasks`` and ``GET /tasks/{task_id}`` — read the task graph.

These are read-only views into ``backend.services.task_store``. We
don't expose mutation over HTTP yet — task creation / claiming /
completion goes through the agent's tools (and via them the lead's
permission middleware). When the React frontend lands and a human
needs to mark a task done from the UI directly, we'll add a
permission-aware mutation route.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from backend.services import task_store

router = APIRouter()


def _serialize(task: task_store.Task) -> dict[str, Any]:
    """Render a Task to a JSON-friendly dict (with the ``can_start`` flag)."""
    out = asdict(task)
    out["can_start"] = task_store.can_start(task.id)
    return out


@router.get("/tasks")
def list_tasks() -> dict[str, Any]:
    """All tasks on disk, newest-first by id (``task_<unix>_<rand>``).

    Returns a flat list. Filtering happens client-side because the
    catalog is small.
    """
    tasks = sorted(task_store.list_tasks(), key=lambda t: t.id, reverse=True)
    return {"tasks": [_serialize(t) for t in tasks]}


@router.get("/tasks/{task_id}")
def get_task(task_id: str) -> dict[str, Any]:
    """One task by id; 404 if missing."""
    try:
        task = task_store.load_task(task_id)
    except task_store.TaskNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _serialize(task)
