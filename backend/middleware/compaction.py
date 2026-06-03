"""Compaction: automatic summarization + large-tool-result spilling.

Two complementary middleware ship together:

* ``LargeToolResultMiddleware`` — wraps each tool call. When a tool's
  result exceeds the configured byte threshold, the body is spilled to
  ``.task_outputs/tool-results/<id>.txt`` and the message the model sees
  is replaced by a small ``<persisted-output>`` pointer with a 2 KB
  preview. This keeps a single bad tool call from blowing past the
  context window before ``SummarizationMiddleware`` even has a chance
  to react.

* ``SummarizationMiddleware`` (built-in) — fires when the message log
  crosses a token threshold and replaces older messages with a
  generated summary. We just configure it; we don't subclass.

The factory composes both together, plus the manual ``compact`` tool
(see ``backend.tools.compact``) for "compact right now" behavior.
"""

from __future__ import annotations

from collections.abc import Callable

from langchain.agents.middleware import AgentMiddleware, SummarizationMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import ToolMessage
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.types import Command

from backend.config import settings
from backend.services import transcript


class LargeToolResultMiddleware(AgentMiddleware):
    """Spill oversized tool results to disk; replace inline content with a pointer."""

    def __init__(self, threshold_bytes: int | None = None) -> None:
        super().__init__()
        self._threshold = threshold_bytes or settings.persist_tool_result_threshold

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
    ) -> ToolMessage | Command:
        result = handler(request)
        # Only mutate plain ToolMessages — Commands carry richer state and
        # should be left alone (they may already reflect deliberate state
        # updates from compact / future custom tools).
        if not isinstance(result, ToolMessage):
            return result

        body = result.content if isinstance(result.content, str) else str(result.content)
        if len(body) < self._threshold:
            return result

        tool_use_id = result.tool_call_id or request.tool_call.get("id") or "unknown"
        _, pointer = transcript.persist_large_tool_result(tool_use_id, body)
        # Build a fresh ToolMessage so we don't mutate the original (it may
        # be referenced elsewhere by LangChain's caching).
        return ToolMessage(
            content=pointer,
            tool_call_id=result.tool_call_id,
            name=result.name,
            status=result.status,
        )


def build_summarization_middleware(model: BaseChatModel) -> SummarizationMiddleware:
    """Configure SummarizationMiddleware with our settings.

    We use the *same* model the agent runs on for summarization. A future
    optimization could route this to a smaller/cheaper model — the
    constructor accepts either a ``BaseChatModel`` instance or a
    ``provider:model`` string.
    """
    return SummarizationMiddleware(
        model=model,
        trigger=("tokens", settings.context_compact_trigger_tokens),
        keep=("messages", settings.context_compact_keep_messages),
    )
