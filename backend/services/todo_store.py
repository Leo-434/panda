"""Per-session todo list backed by ``.tasks/current_todos.json``.

The agent treats this as a scratch pad for in-flight work. The
``todo_reminder`` middleware nudges the agent to keep it fresh.

The file format mirrors ``code.py``: a flat JSON array where each entry is
``{"content": str, "status": "pending"|"in_progress"|"completed"}``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal, TypedDict

from backend.config import TASKS_DIR

TodoStatus = Literal["pending", "in_progress", "completed"]
VALID_STATUSES: set[str] = {"pending", "in_progress", "completed"}


class Todo(TypedDict):
    content: str
    status: TodoStatus


def _path(tasks_dir: Path | None = None) -> Path:
    return (tasks_dir or TASKS_DIR) / "current_todos.json"


def write_todos(todos: list[dict], tasks_dir: Path | None = None) -> int:
    """Validate and overwrite the todo list. Returns the number of items written.

    Raises ``ValueError`` on invalid input — the calling tool turns that into
    an error string for the model.
    """
    for i, todo in enumerate(todos):
        if not isinstance(todo, dict):
            raise ValueError(f"todos[{i}] must be a dict")
        if "content" not in todo or "status" not in todo:
            raise ValueError(f"todos[{i}] missing 'content' or 'status'")
        if todo["status"] not in VALID_STATUSES:
            raise ValueError(
                f"todos[{i}].status must be one of {sorted(VALID_STATUSES)}, "
                f"got {todo['status']!r}"
            )
    path = _path(tasks_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(todos, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(todos)


def read_todos(tasks_dir: Path | None = None) -> list[Todo]:
    """Return the current todos, or ``[]`` if none have been written yet."""
    path = _path(tasks_dir)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data if isinstance(data, list) else []
