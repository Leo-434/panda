"""Filesystem primitives shared by every file-touching tool.

These functions are deliberately small and synchronous. The agent-facing
``@tool`` versions in ``backend.tools.filesystem`` add docstrings, parameter
schemas, and any per-call extras.
"""

from __future__ import annotations

import glob as _glob
import subprocess
from pathlib import Path

from backend.config import WORKDIR
from backend.utils.safe_path import PathEscapeError, safe_path

BASH_TIMEOUT_SECONDS = 120
MAX_BASH_OUTPUT_BYTES = 50_000


def run_bash(command: str, cwd: Path | None = None) -> str:
    """Execute ``command`` in a shell. Returns combined stdout+stderr (truncated)."""
    try:
        completed = subprocess.run(
            command,
            shell=True,
            cwd=cwd or WORKDIR,
            capture_output=True,
            text=True,
            timeout=BASH_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return f"Error: command timed out after {BASH_TIMEOUT_SECONDS}s"
    output = (completed.stdout + completed.stderr).strip()
    if not output:
        return "(no output)"
    if len(output) > MAX_BASH_OUTPUT_BYTES:
        return output[:MAX_BASH_OUTPUT_BYTES] + f"\n... (truncated at {MAX_BASH_OUTPUT_BYTES} bytes)"
    return output


def read_file(
    path: str,
    limit: int | None = None,
    offset: int = 0,
    cwd: Path | None = None,
) -> str:
    """Return file contents (optionally sliced by line offset/limit)."""
    try:
        target = safe_path(path, cwd)
    except PathEscapeError as e:
        return f"Error: {e}"
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return f"Error: file not found: {path}"
    except OSError as e:
        return f"Error: {e}"

    lines = text.splitlines()
    offset = max(int(offset or 0), 0)
    lines = lines[offset:]
    if limit is not None and limit < len(lines):
        kept = lines[:limit]
        return "\n".join(kept) + f"\n... ({len(lines) - limit} more lines)"
    return "\n".join(lines)


def write_file(path: str, content: str, cwd: Path | None = None) -> str:
    """Create or overwrite ``path`` with ``content``."""
    try:
        target = safe_path(path, cwd)
    except PathEscapeError as e:
        return f"Error: {e}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Wrote {len(content)} bytes to {path}"


def edit_file(path: str, old_text: str, new_text: str, cwd: Path | None = None) -> str:
    """Replace the first occurrence of ``old_text`` with ``new_text``.

    Refuses to apply when ``old_text`` is missing or appears more than once,
    so the agent has to disambiguate.
    """
    try:
        target = safe_path(path, cwd)
    except PathEscapeError as e:
        return f"Error: {e}"
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return f"Error: file not found: {path}"

    occurrences = text.count(old_text)
    if occurrences == 0:
        return f"Error: old_text not found in {path}"
    if occurrences > 1:
        return (
            f"Error: old_text appears {occurrences} times in {path}; "
            "include more context so it is unique."
        )
    target.write_text(text.replace(old_text, new_text, 1), encoding="utf-8")
    return f"Edited {path}"


def glob_files(pattern: str, cwd: Path | None = None) -> str:
    """List files matching ``pattern`` (relative to ``cwd``), one per line."""
    base = (cwd or WORKDIR).resolve()
    matches: list[str] = []
    for match in _glob.glob(pattern, root_dir=base, recursive=True):
        try:
            resolved = (base / match).resolve()
            resolved.relative_to(base)
        except ValueError:
            continue
        matches.append(match)
    return "\n".join(matches) if matches else "(no matches)"
