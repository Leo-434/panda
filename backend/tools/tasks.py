"""Task graph tools exposed to the agent.

Five tools mirror ``code.py``: ``create_task``, ``list_tasks``,
``get_task``, ``claim_task``, ``complete_task``. The actual state
machine lives in :mod:`backend.services.task_store`; these are thin
wrappers that translate exceptions into agent-friendly strings.

When a claimed task has a bound worktree, the tool returns its path so
the agent can run subsequent file operations against absolute paths
inside the worktree. ``claim_task`` and ``complete_task`` also update
the agent's ``active_worktree`` state field via ``Command``, which
:class:`backend.middleware.prompt_assembly.PromptAssemblyMiddleware`
reads to surface a "Active worktree" section in the system prompt.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Annotated

from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.types import Command

from backend.config import WORKTREES_DIR
from backend.services import task_store


@tool
def create_task(
    subject: str,
    description: str = "",
    blocked_by: list[str] | None = None,
) -> str:
    """Create a new pending task in the project task graph.

    Args:
        subject: Short imperative title (e.g. ``"Add SSE endpoint"``).
        description: Optional longer text the claimer will read.
        blocked_by: List of existing task IDs this task waits for. The
            agent cannot ``claim_task`` until every blocker is completed.
    """
    task = task_store.create_task(
        subject=subject, description=description, blocked_by=blocked_by
    )
    deps = f" (blocked by {', '.join(blocked_by)})" if blocked_by else ""
    return f"Created {task.id}: {task.subject}{deps}"


@tool
def list_tasks() -> str:
    """List all tasks with status, owner, and bound worktree (if any)."""
    tasks = task_store.list_tasks()
    if not tasks:
        return "No tasks."
    lines = []
    for t in tasks:
        suffix = ""
        if t.owner:
            suffix += f" by {t.owner}"
        if t.worktree:
            suffix += f" (wt:{t.worktree})"
        if t.blockedBy:
            suffix += f" [blockedBy: {', '.join(t.blockedBy)}]"
        lines.append(f"  {t.id}: {t.subject} [{t.status}]{suffix}")
    return "\n".join(lines)


@tool
def get_task(task_id: str) -> str:
    """Return the full JSON record for a task."""
    try:
        task = task_store.load_task(task_id)
    except task_store.TaskNotFoundError:
        return f"Error: task {task_id} not found"
    return json.dumps(asdict(task), indent=2, ensure_ascii=False)


@tool
def claim_task(
    task_id: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Command:
    """Mark a pending task as in_progress under the lead agent's name.

    Fails if the task is already claimed, completed, or has unmet
    dependencies. When the task has a bound worktree, the response
    includes its absolute path *and* updates the agent's
    ``active_worktree`` state field so subsequent system prompts surface
    the active workspace.
    """
    try:
        task = task_store.claim_task(task_id, owner="lead")
    except task_store.TaskNotFoundError:
        return _tool_response(tool_call_id, f"Error: task {task_id} not found")
    except ValueError as e:
        return _tool_response(tool_call_id, f"Cannot claim: {e}")

    msg = f"Claimed {task.id}: {task.subject} → in_progress"
    update: dict = {}
    if task.worktree:
        wt_path = WORKTREES_DIR / task.worktree
        msg += (
            f"\nWorktree bound: {wt_path}\n"
            "Use absolute paths under that directory for file edits."
        )
        update["active_worktree"] = str(wt_path)
    return _tool_response(tool_call_id, msg, extra_update=update)


@tool
def complete_task(
    task_id: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
) -> Command:
    """Move an in_progress task to completed and report newly-unblocked siblings.

    Also clears the agent's ``active_worktree`` state field — the next
    system prompt will no longer mention the just-completed worktree.
    """
    try:
        task, unblocked = task_store.complete_task(task_id)
    except task_store.TaskNotFoundError:
        return _tool_response(tool_call_id, f"Error: task {task_id} not found")
    except ValueError as e:
        return _tool_response(tool_call_id, f"Cannot complete: {e}")

    msg = f"Completed {task.id}: {task.subject}"
    if unblocked:
        names = ", ".join(f"{t.id} ({t.subject})" for t in unblocked)
        msg += f"\nNewly unblocked: {names}"
    return _tool_response(
        tool_call_id, msg, extra_update={"active_worktree": None}
    )


def _tool_response(
    tool_call_id: str, content: str, extra_update: dict | None = None
) -> Command:
    """Helper: build a ``Command`` carrying both a ToolMessage and state.

    Tools that touch agent state must return a ``Command`` so the state
    update goes through LangGraph's reducers correctly. We wrap the
    string-returning common case in this helper so each tool stays small.
    """
    update: dict = {
        "messages": [ToolMessage(content=content, tool_call_id=tool_call_id)]
    }
    if extra_update:
        update.update(extra_update)
    return Command(update=update)


PHASE4_TASK_TOOLS = [create_task, list_tasks, get_task, claim_task, complete_task]
