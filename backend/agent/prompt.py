"""System-prompt building blocks.

The prompt is composed from sections so each phase can plug in its own
context (skills catalog in Phase 3, MCP server list in Phase 5, active
teammates in Phase 7, ...).

In Phase 1 we hand a static string to ``create_agent``. Phase 2 will move
this into a ``PromptAssemblyMiddleware`` so the prompt can be rebuilt every
turn from live state without changing tool code.
"""

from __future__ import annotations

from datetime import datetime

from backend.config import WORKDIR

IDENTITY = (
    "You are learn-agent, a coding assistant. You act on behalf of the user "
    "by calling tools — read files, run commands, edit code, install things. "
    "Prefer doing over explaining. When uncertain, inspect the workspace "
    "before guessing."
)

TOOL_GUIDANCE = (
    "Tool use guidelines:\n"
    "- Use bash for git, builds, scripts, and quick directory inspection.\n"
    "- Use read_file before editing; use edit_file (with unique context) for "
    "small surgical changes; use write_file for new files or full rewrites.\n"
    "- Use glob_files to discover files by pattern.\n"
    "- If a command would be destructive (rm -rf, sudo, ...), explain why "
    "and let the permission system intervene rather than trying to bypass it."
)


def workspace_section() -> str:
    return f"Working directory: {WORKDIR}"


def time_section() -> str:
    return f"Current time: {datetime.now().isoformat(timespec='seconds')}"


def build_system_prompt() -> str:
    """Return the Phase-1 system prompt as a single string."""
    return "\n\n".join([IDENTITY, TOOL_GUIDANCE, workspace_section(), time_section()])
