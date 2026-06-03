"""Task graph: durable, file-backed, dependency-aware.

Each Task is a single JSON file under ``.tasks/``. This is a deliberate
choice over a database — tasks are inspectable on disk, transactionally
trivial (one file per task), and survive restarts without any setup.

State machine::

    pending  ──claim──>  in_progress  ──complete──>  completed
       ▲
       │ blockedBy: pending tasks cannot be claimed until their
       │ dependencies are completed.

The lead agent (Phase 4) and teammates (Phase 7) both call into this
service through their respective tools.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from backend.config import TASKS_DIR

TaskStatus = Literal["pending", "in_progress", "completed"]
VALID_STATUSES: set[str] = {"pending", "in_progress", "completed"}


class TaskNotFoundError(LookupError):
    """Raised when a task ID has no on-disk record."""


@dataclass
class Task:
    """One unit of work. Persisted as ``.tasks/<id>.json``."""

    id: str
    subject: str
    description: str
    status: TaskStatus
    owner: str | None
    blockedBy: list[str] = field(default_factory=list)
    worktree: str | None = None


# --- helpers -----------------------------------------------------------------


def _path(task_id: str, tasks_dir: Path | None = None) -> Path:
    return (tasks_dir or TASKS_DIR) / f"{task_id}.json"


def _new_id() -> str:
    return f"task_{int(time.time())}_{random.randint(0, 9999):04d}"


# --- CRUD --------------------------------------------------------------------


def create_task(
    subject: str,
    description: str = "",
    blocked_by: list[str] | None = None,
    tasks_dir: Path | None = None,
) -> Task:
    """Create a new ``pending`` task and write it to disk."""
    base = tasks_dir or TASKS_DIR
    base.mkdir(parents=True, exist_ok=True)
    task = Task(
        id=_new_id(),
        subject=subject.strip(),
        description=description,
        status="pending",
        owner=None,
        blockedBy=list(blocked_by or []),
    )
    save_task(task, tasks_dir=tasks_dir)
    return task


def save_task(task: Task, tasks_dir: Path | None = None) -> None:
    """Persist a task to disk (atomic-ish: write whole file in one syscall)."""
    base = tasks_dir or TASKS_DIR
    base.mkdir(parents=True, exist_ok=True)
    _path(task.id, base).write_text(
        json.dumps(asdict(task), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_task(task_id: str, tasks_dir: Path | None = None) -> Task:
    """Load a single task. Raises ``TaskNotFoundError`` if missing."""
    target = _path(task_id, tasks_dir)
    if not target.exists():
        raise TaskNotFoundError(task_id)
    data = json.loads(target.read_text(encoding="utf-8"))
    return Task(**data)


def list_tasks(tasks_dir: Path | None = None) -> list[Task]:
    """Return all tasks, sorted by their on-disk filename (creation order)."""
    base = tasks_dir or TASKS_DIR
    if not base.exists():
        return []
    out: list[Task] = []
    for child in sorted(base.glob("task_*.json")):
        try:
            out.append(Task(**json.loads(child.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError, TypeError):
            # A corrupt file shouldn't break listing for the rest. We skip
            # silently here — the tool layer can decide whether to surface.
            continue
    return out


# --- state machine -----------------------------------------------------------


def can_start(task_id: str, tasks_dir: Path | None = None) -> bool:
    """True iff every blocker exists on disk and is ``completed``."""
    task = load_task(task_id, tasks_dir=tasks_dir)
    for dep_id in task.blockedBy:
        dep_path = _path(dep_id, tasks_dir)
        if not dep_path.exists():
            return False
        try:
            dep = Task(**json.loads(dep_path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, TypeError):
            return False
        if dep.status != "completed":
            return False
    return True


def claim_task(
    task_id: str,
    owner: str = "agent",
    tasks_dir: Path | None = None,
) -> Task:
    """Mark a pending+unblocked task as ``in_progress`` for ``owner``.

    Raises ``ValueError`` with a human-readable message on any state
    mismatch (already claimed, dependencies not done, already completed).
    """
    task = load_task(task_id, tasks_dir=tasks_dir)
    if task.status != "pending":
        raise ValueError(f"task {task_id} is {task.status}, cannot claim")
    if task.owner:
        raise ValueError(f"task {task_id} already owned by {task.owner!r}")
    if not can_start(task_id, tasks_dir=tasks_dir):
        unmet = [
            d
            for d in task.blockedBy
            if not _path(d, tasks_dir).exists()
            or load_task(d, tasks_dir=tasks_dir).status != "completed"
        ]
        raise ValueError(f"task {task_id} blocked by: {unmet}")
    task.owner = owner
    task.status = "in_progress"
    save_task(task, tasks_dir=tasks_dir)
    return task


def complete_task(
    task_id: str, tasks_dir: Path | None = None
) -> tuple[Task, list[Task]]:
    """Move a task to ``completed`` and report any newly-unblocked siblings."""
    task = load_task(task_id, tasks_dir=tasks_dir)
    if task.status != "in_progress":
        raise ValueError(f"task {task_id} is {task.status}, cannot complete")
    task.status = "completed"
    save_task(task, tasks_dir=tasks_dir)

    newly_unblocked: list[Task] = []
    for sibling in list_tasks(tasks_dir=tasks_dir):
        if sibling.status != "pending" or not sibling.blockedBy:
            continue
        if can_start(sibling.id, tasks_dir=tasks_dir):
            newly_unblocked.append(sibling)
    return task, newly_unblocked


def bind_worktree(
    task_id: str, worktree_name: str, tasks_dir: Path | None = None
) -> Task:
    """Attach a worktree name to a task. The worktree itself is managed
    by ``backend.services.worktree_store``."""
    task = load_task(task_id, tasks_dir=tasks_dir)
    task.worktree = worktree_name
    save_task(task, tasks_dir=tasks_dir)
    return task
