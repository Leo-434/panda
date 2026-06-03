"""Git worktree management.

A *worktree* is a separate working directory tied to its own branch in
the same repository. ``learn-agent`` uses worktrees to isolate
in-progress work — particularly when teammates (Phase 7) take on tasks
that should not touch the main checkout.

This service is a thin wrapper around ``git worktree`` with three
guarantees the raw command can't give us:

1. **Strict name validation** before git is ever invoked, so the worktree
   path is always a known-safe filename.
2. **Change detection** before removal, so an agent can't silently throw
   away uncommitted edits unless the caller explicitly opts in.
3. **Audit log** at ``.worktrees/events.jsonl`` so a human can always
   reconstruct who created/removed what and when.

The service does not itself know about tasks; ``backend.services.task_store``
binds a worktree name to a Task via ``bind_worktree``.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from backend.config import WORKDIR, WORKTREES_DIR

# Worktree names must be a single filename segment with no funny business.
_VALID_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
GIT_TIMEOUT_SECONDS = 30


class WorktreeError(RuntimeError):
    """Raised for any worktree operation failure (validation, git, FS)."""


@dataclass
class WorktreeChanges:
    """Result of inspecting a worktree for in-progress work."""

    files_changed: int
    unpushed_commits: int

    @property
    def is_dirty(self) -> bool:
        return self.files_changed > 0 or self.unpushed_commits > 0


def validate_name(name: str) -> None:
    """Raise ``WorktreeError`` if ``name`` is not safe to use as a path."""
    if not name:
        raise WorktreeError("worktree name cannot be empty")
    if name in {".", ".."}:
        raise WorktreeError(f"{name!r} is not a valid worktree name")
    if not _VALID_NAME_RE.match(name):
        raise WorktreeError(
            f"invalid worktree name {name!r}: only letters, digits, dots, "
            "underscores, dashes (1-64 chars)"
        )


# --- low-level git -----------------------------------------------------------


def _run_git(args: list[str], cwd: Path | None = None) -> tuple[bool, str]:
    """Run ``git <args>`` and return (ok, combined-output)."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd or WORKDIR,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        return False, "git executable not found on PATH"
    except subprocess.TimeoutExpired:
        return False, "git operation timed out"
    output = (result.stdout + result.stderr).strip() or "(no output)"
    return result.returncode == 0, output[:5000]


# --- audit log ---------------------------------------------------------------


def _events_path() -> Path:
    return WORKTREES_DIR / "events.jsonl"


def _log_event(event: str, name: str, task_id: str = "") -> None:
    WORKTREES_DIR.mkdir(parents=True, exist_ok=True)
    with _events_path().open("a", encoding="utf-8") as f:
        f.write(
            json.dumps(
                {"event": event, "worktree": name, "task_id": task_id, "ts": time.time()}
            )
            + "\n"
        )


def read_events() -> list[dict]:
    """Read the worktree audit log (used by tests / debugging tools)."""
    path = _events_path()
    if not path.exists():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


# --- inspection --------------------------------------------------------------


def count_changes(path: Path) -> WorktreeChanges:
    """Count uncommitted file changes and unpushed commits in a worktree."""
    try:
        files_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=path,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        files_changed = sum(
            1 for line in files_proc.stdout.strip().splitlines() if line.strip()
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        return WorktreeChanges(files_changed=-1, unpushed_commits=-1)

    # @{push} fails if no upstream is set. That's a normal state for fresh
    # branches; we treat it as "no unpushed commits we know about".
    try:
        commits_proc = subprocess.run(
            ["git", "log", "@{push}..HEAD", "--oneline"],
            cwd=path,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_SECONDS,
        )
        if commits_proc.returncode != 0:
            unpushed = 0
        else:
            unpushed = sum(
                1 for line in commits_proc.stdout.strip().splitlines() if line.strip()
            )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        unpushed = -1
    return WorktreeChanges(files_changed=files_changed, unpushed_commits=unpushed)


def list_worktrees() -> list[str]:
    """Return the names of worktrees managed by this project."""
    if not WORKTREES_DIR.exists():
        return []
    return [p.name for p in WORKTREES_DIR.iterdir() if p.is_dir()]


def worktree_path(name: str) -> Path:
    return WORKTREES_DIR / name


# --- mutating operations -----------------------------------------------------


def create_worktree(name: str, task_id: str = "") -> Path:
    """Create ``.worktrees/<name>`` on a new branch ``wt/<name>``.

    Always validates the name *before* git is invoked so a bad name fails
    fast with a clean message rather than a cryptic git error.
    """
    validate_name(name)
    WORKTREES_DIR.mkdir(parents=True, exist_ok=True)
    path = worktree_path(name)
    if path.exists():
        raise WorktreeError(f"worktree {name!r} already exists at {path}")
    ok, output = _run_git(
        ["worktree", "add", str(path), "-b", f"wt/{name}", "HEAD"]
    )
    if not ok:
        raise WorktreeError(f"git failed: {output}")
    _log_event("create", name, task_id=task_id)
    return path


def remove_worktree(name: str, discard_changes: bool = False) -> None:
    """Tear down a worktree.

    Refuses to proceed when uncommitted/unpushed changes exist unless
    ``discard_changes=True``. The branch ``wt/<name>`` is also deleted.
    """
    validate_name(name)
    path = worktree_path(name)
    if not path.exists():
        raise WorktreeError(f"worktree {name!r} not found at {path}")

    if not discard_changes:
        changes = count_changes(path)
        if changes.files_changed < 0 or changes.unpushed_commits < 0:
            raise WorktreeError(
                "cannot verify worktree status; pass discard_changes=true to force"
            )
        if changes.is_dirty:
            raise WorktreeError(
                f"worktree {name!r} has {changes.files_changed} file(s) changed "
                f"and {changes.unpushed_commits} unpushed commit(s); "
                "pass discard_changes=true or use keep_worktree"
            )

    ok, output = _run_git(["worktree", "remove", str(path), "--force"])
    if not ok:
        raise WorktreeError(f"git worktree remove failed: {output}")
    # Best-effort branch cleanup; if the branch never existed (already
    # deleted) we ignore the error, matching code.py's behavior.
    _run_git(["branch", "-D", f"wt/{name}"])
    _log_event("remove", name)


def keep_worktree(name: str) -> Path:
    """Mark a worktree as 'kept' — leaves it on disk for human follow-up."""
    validate_name(name)
    path = worktree_path(name)
    if not path.exists():
        raise WorktreeError(f"worktree {name!r} not found at {path}")
    _log_event("keep", name)
    return path
