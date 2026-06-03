"""Subagent factory.

A *subagent* is a separate ``create_agent`` instance, with a reduced
toolset, that the lead agent invokes via the ``task`` tool. It's used for
focused, self-contained work — investigations, isolated edits, anything
that benefits from a clean context window.

Design choices:

* **No recursion.** Subagents never see the ``task`` tool — they cannot
  spawn their own subagent. This caps the call depth at 1 and matches
  ``code.py``'s ``SUB_SYSTEM`` constraint ("Do not spawn more agents.").
* **No session-scope tools.** ``todo_write``, ``compact``, MCP/teammate/
  cron/worktree tools are all hidden from subagents — they belong to the
  lead's session, not to a focused worker.
* **No persistence.** Subagents run without a checkpointer; their state
  lives only for the duration of one ``task`` call.
* **Same model, same provider.** We deliberately reuse the lead's model
  configuration so a subagent inherits the user's provider/keys without
  any extra setup.
"""

from __future__ import annotations

from langchain.agents import create_agent

from backend.tools.filesystem import PHASE1_TOOLS

SUBAGENT_SYSTEM_PROMPT = (
    "You are a focused subagent inside the learn-agent project. The lead "
    "agent has delegated one specific task to you. Use tools to complete "
    "it, then return a single concise final summary as your last message — "
    "what you found / changed / produced. Do not chat. Do not spawn more "
    "agents."
)


def build_subagent(model):
    """Construct a one-shot subagent.

    Args:
        model: A LangChain chat model (already initialized). The factory
            does *not* call ``init_chat_model`` itself — that lets the
            caller share a single client and avoid duplicate auth.

    Returns:
        A compiled ``create_agent`` graph with no checkpointer and no
        middleware. Tool execution is unfiltered: callers should only
        invoke a subagent from within an already-permission-gated lead.
    """
    return create_agent(
        model=model,
        tools=PHASE1_TOOLS,  # filesystem only — see module docstring
        system_prompt=SUBAGENT_SYSTEM_PROMPT,
    )
