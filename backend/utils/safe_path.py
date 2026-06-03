"""Path-sandboxing helper used by every filesystem-touching tool.

Mirrors ``safe_path`` from the reference ``code.py``. The agent must not be
able to read or write outside the workspace (or its assigned worktree).
"""

from __future__ import annotations

from pathlib import Path

from backend.config import WORKDIR


class PathEscapeError(ValueError):
    """Raised when a tool tries to access a path outside the sandbox."""


def safe_path(relative_or_absolute: str, cwd: Path | None = None) -> Path:
    """Resolve ``relative_or_absolute`` and ensure it stays inside ``cwd``.

    ``cwd`` defaults to the project workspace. When a teammate is bound to a
    worktree, callers pass that worktree path so the teammate is isolated to
    its branch.

    Raises ``PathEscapeError`` if the resolved path escapes the sandbox.
    """
    base = (cwd or WORKDIR).resolve()
    candidate = (base / relative_or_absolute).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as e:
        raise PathEscapeError(f"Path escapes workspace: {relative_or_absolute}") from e
    return candidate
