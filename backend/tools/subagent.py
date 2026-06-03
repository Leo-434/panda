"""``task`` — spawn a subagent, run it to completion, return its summary.

The lead agent calls this when it wants a clean context window for a
focused piece of work. The subagent runs synchronously here (matches
``code.py``'s ``spawn_subagent``); Phase 7 introduces async teammates,
which are a different mechanism for a different use-case.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

from backend.agent.model_builder import build_model
from backend.agent.subagent import build_subagent

# Recursion guard — stops the agent factory loop if a subagent's tool list
# accidentally regrows the ``task`` tool. The current factory excludes it,
# but this is a cheap belt-and-braces check.
MAX_SUBAGENT_TURNS = 30


def _final_text(messages: Iterable[Any]) -> str:
    """Walk messages from the end; return the first AI text we see."""
    last_text = ""
    for m in reversed(list(messages)):
        if getattr(m, "type", None) != "ai":
            continue
        content = getattr(m, "content", "")
        if isinstance(content, list):
            text = "".join(
                (b.get("text", "") if isinstance(b, dict) else str(b)) for b in content
            )
        else:
            text = str(content)
        if text.strip():
            last_text = text.strip()
            break
    return last_text or "(subagent finished without a text summary)"


@tool
def task(description: str) -> str:
    """Launch a focused subagent for a specific task.

    The subagent has filesystem tools only (no recursion, no session-scope
    tools) and runs to completion. Only its final summary is returned —
    intermediate tool calls do not pollute the lead's context.

    Use this when the work is self-contained: investigations, scoped
    edits, small refactors. For anything that needs ongoing back-and-forth
    with the user, do it in the lead instead.

    Args:
        description: What the subagent should do. Be specific — this is
            the entire prompt the subagent sees. Include any file paths,
            constraints, or acceptance criteria.
    """
    model = build_model()
    sub = build_subagent(model)
    result = sub.invoke({"messages": [HumanMessage(content=description)]})
    return _final_text(result.get("messages", []))


PHASE3_SUBAGENT_TOOLS = [task]
