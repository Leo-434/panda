"""Worktree tools.

Three tools mirror ``code.py``: ``create_worktree``,
``remove_worktree``, ``keep_worktree``. They wrap
:mod:`backend.services.worktree_store`, translating any
``WorktreeError`` into an agent-friendly string instead of raising.

When ``create_worktree`` is called with a ``task_id``, the worktree is
also bound to that task in the task store — so a later ``claim_task``
will surface the worktree path automatically.
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import task_store, worktree_store


@tool
def create_worktree(name: str, task_id: str = "") -> str:
    """Create an isolated git worktree under ``.worktrees/<name>``.

    The new worktree is checked out on a fresh branch ``wt/<name>`` based
    on ``HEAD``. When ``task_id`` is provided, the worktree is bound to
    that task — ``claim_task(task_id)`` will then surface this path.

    Args:
        name: Single segment, ``[A-Za-z0-9._-]{1,64}``.
        task_id: Optional task ID to bind the new worktree to.
    """
    if task_id:
        try:
            task_store.load_task(task_id)
        except task_store.TaskNotFoundError:
            return f"Error: task {task_id} not found"

    try:
        path = worktree_store.create_worktree(name, task_id=task_id)
    except worktree_store.WorktreeError as e:
        return f"Error: {e}"

    if task_id:
        task_store.bind_worktree(task_id, name)
        return f"Worktree {name!r} created at {path}\nBound to task {task_id}"
    return f"Worktree {name!r} created at {path}"


@tool
def remove_worktree(name: str, discard_changes: bool = False) -> str:
    """Tear down a worktree and delete its branch.

    Refuses to proceed when uncommitted edits or unpushed commits exist
    unless ``discard_changes=true``. Use ``keep_worktree`` instead if
    you want to leave the directory for human review.
    """
    try:
        worktree_store.remove_worktree(name, discard_changes=discard_changes)
    except worktree_store.WorktreeError as e:
        return f"Error: {e}"
    return f"Worktree {name!r} removed"


@tool
def keep_worktree(name: str) -> str:
    """Mark a worktree as kept (audit-logged) for human follow-up.

    The directory and branch stay on disk; this only records the intent.
    """
    try:
        path = worktree_store.keep_worktree(name)
    except worktree_store.WorktreeError as e:
        return f"Error: {e}"
    return f"Worktree {name!r} kept at {path} (branch wt/{name})"


PHASE4_WORKTREE_TOOLS = [create_worktree, remove_worktree, keep_worktree]
