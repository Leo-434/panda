"""Filesystem tools exposed to the agent.

The thin ``@tool`` wrappers map to ``backend.services.filesystem``. The agent
sees Pydantic-style type hints; the service does the actual work.

In Phase 1 these tools always run against the project working directory.
Phase 4 introduces worktree-aware ``cwd`` injection via runtime context.
Phase 6 adds an opt-in ``run_in_background`` switch on ``bash`` that
hands long-running commands off to ``backend.services.background``; a
``task_notification`` is then injected by ``BackgroundInjectMiddleware``
when the job finishes.
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import background as bg
from backend.services import filesystem as fs


@tool
def bash(command: str, run_in_background: bool = False) -> str:
    """Run a shell command in the workspace.

    Returns the combined stdout/stderr (truncated for very large outputs).
    Use this for git, build commands, running scripts, etc. Avoid destructive
    commands without a clear reason — the permission middleware will pause
    them for human approval.

    Args:
        command: Shell command to run.
        run_in_background: When ``True``, the command is dispatched to a
            daemon thread and the tool returns immediately with a
            ``bg_NNNN`` task id. The agent will be notified via a
            ``<task_notification>`` user message once the command
            finishes. Use this for installs, builds, or test suites that
            otherwise block the conversation. The same auto-dispatch
            kicks in implicitly for known slow commands (``pip install``,
            ``npm install``, ``cargo build``, ``pytest``, ...).
    """
    should_background = run_in_background or bg.is_slow_operation(command)
    if should_background:
        task = bg.get_runner().submit(command)
        reason = "explicit" if run_in_background else "slow heuristic"
        return (
            f"[Background task {task.id} started — {reason}]\n"
            f"Command: {command}\n"
            f"You will receive a <task_notification> user message when it finishes."
        )
    return fs.run_bash(command)


@tool
def read_file(path: str, limit: int | None = None, offset: int = 0) -> str:
    """Read a UTF-8 text file from the workspace.

    Args:
        path: Workspace-relative path.
        limit: Maximum number of lines to return (None = whole file).
        offset: 0-based line offset to start reading from.
    """
    return fs.read_file(path, limit=limit, offset=offset)


@tool
def write_file(path: str, content: str) -> str:
    """Create or overwrite a file with the given content.

    The parent directory is created if missing. Returns the number of bytes
    written.
    """
    return fs.write_file(path, content)


@tool
def edit_file(path: str, old_text: str, new_text: str) -> str:
    """Replace exactly one occurrence of ``old_text`` with ``new_text``.

    Fails if ``old_text`` is missing or appears more than once — include
    enough context to make the match unique.
    """
    return fs.edit_file(path, old_text, new_text)


@tool
def glob_files(pattern: str) -> str:
    """List files in the workspace matching a glob pattern.

    Examples: ``"**/*.py"``, ``"backend/tools/*.py"``, ``"docs/*.md"``.
    """
    return fs.glob_files(pattern)


# Convenience export: every Phase-1 tool the agent should have.
PHASE1_TOOLS = [bash, read_file, write_file, edit_file, glob_files]
