"""``todo_write`` — the agent's session-scope task list.

The agent uses this to keep its own plan visible across turns. The
``TodoReminderMiddleware`` (Phase 2) nudges the agent to keep this fresh
when too many turns pass without a call.

This is *separate* from the persistent task graph (Phase 4); think of it
as a scratch pad, not a project tracker.
"""

from __future__ import annotations

from typing import Annotated

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from backend.services import todo_store


class _TodoItem(BaseModel):
    content: str = Field(description="What to do.")
    status: str = Field(
        description="One of: pending, in_progress, completed.",
    )


@tool
def todo_write(
    todos: Annotated[
        list[_TodoItem],
        "Full replacement list of todos. Each item has 'content' and 'status' "
        "(pending|in_progress|completed). Send the entire list every time — "
        "this overwrites the previous one.",
    ],
) -> str:
    """Replace the agent's working todo list.

    Use this at the start of any non-trivial task to plan, and update it as
    you finish steps. The reminder middleware will nudge you if you go
    several turns without calling it.
    """
    payload = [item.model_dump() for item in todos]
    try:
        n = todo_store.write_todos(payload)
    except ValueError as e:
        return f"Error: {e}"
    return f"Updated {n} todo(s)"


PHASE2_TODO_TOOLS = [todo_write]
