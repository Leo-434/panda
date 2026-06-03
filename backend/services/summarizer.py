"""Single-shot summarization helper used by the manual ``compact`` tool.

The auto-compaction in ``CompactionMiddleware`` delegates to LangChain's
``SummarizationMiddleware``. When the model calls the ``compact`` tool we
need the same behavior on demand, so we expose a small helper that:

1. Renders the message history to text.
2. Asks the configured chat model for a structured summary.
3. Returns the summary string.

We keep it deliberately model-agnostic — the same model that runs the
agent does the summarization. A future phase could route this to a
cheaper model (mirroring ``code.py``'s pattern), but the current design
already works on any provider.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage

SUMMARIZER_PROMPT = (
    "Summarize this coding-agent conversation so work can continue. "
    "Preserve: the user's current goal, key findings so far, files that "
    "were created/edited, decisions made, and outstanding work. "
    "Drop chit-chat and verbose tool outputs. "
    "Aim for under 400 words. Output plain text — no preamble, no headings.\n\n"
    "<conversation>\n{conversation}\n</conversation>"
)

# Hard cap on how much history we feed to the summarizer in a single call.
MAX_INPUT_CHARS = 80_000


def _render(messages: Iterable[Any]) -> str:
    """Render messages as ``role: text`` lines for the summarizer prompt."""
    parts: list[str] = []
    for m in messages:
        role = getattr(m, "type", None) or m.__class__.__name__.lower()
        content = getattr(m, "content", None)
        if isinstance(content, list):
            text = " ".join(
                str(b.get("text", b)) if isinstance(b, dict) else str(b)
                for b in content
            )
        else:
            text = "" if content is None else str(content)
        # tool-call envelopes carry args as structured data, include a hint
        tool_calls = getattr(m, "tool_calls", None) or []
        if tool_calls:
            text = (text + " " + json.dumps(list(tool_calls), default=str)).strip()
        parts.append(f"{role}: {text}")
    rendered = "\n".join(parts)
    if len(rendered) > MAX_INPUT_CHARS:
        rendered = rendered[-MAX_INPUT_CHARS:]
    return rendered


def summarize_messages(
    model: BaseChatModel, messages: Iterable[Any], focus: str = ""
) -> str:
    """Return a plain-text summary of ``messages``.

    Args:
        model: A LangChain chat model. Pass the same model the agent uses
            unless you have a reason to pick a cheaper one.
        messages: Iterable of LangChain messages (or dicts).
        focus: Optional hint appended to the prompt — e.g. "preserve
            anything related to the worktree branch foo".
    """
    rendered = _render(messages)
    prompt = SUMMARIZER_PROMPT.format(conversation=rendered)
    if focus.strip():
        prompt += f"\n\nExtra focus from caller: {focus.strip()}"
    response = model.invoke([HumanMessage(content=prompt)])
    content = getattr(response, "content", "")
    if isinstance(content, list):
        return "".join(
            (b.get("text", "") if isinstance(b, dict) else str(b)) for b in content
        ).strip()
    return str(content).strip()
