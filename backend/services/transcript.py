"""Transcript service: snapshot + spill.

Two responsibilities, both kicked off by the compaction middleware:

* ``write_transcript`` — dump the current conversation to
  ``.transcripts/transcript_<ts>.jsonl`` *before* a compaction so the full
  history is recoverable even after summarization throws messages away.

* ``persist_large_tool_result`` — when a tool returns a body bigger than
  ``Settings.persist_tool_result_threshold``, write the full body to
  ``.task_outputs/tool-results/<id>.txt`` and return a tiny pointer text
  the agent gets instead. The model can still ``read_file`` the pointer
  path if it really needs the full content.

Mirrors ``code.py``'s ``write_transcript`` and ``persist_large_output``.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from backend.config import (
    TOOL_RESULTS_DIR,
    TRANSCRIPT_DIR,
    settings,
)


def _stringify_message(message: Any) -> dict[str, Any]:
    """Best-effort JSON-friendly representation of a LangChain message."""
    if isinstance(message, dict):
        return message
    out: dict[str, Any] = {
        "type": getattr(message, "type", message.__class__.__name__.lower()),
        "content": getattr(message, "content", ""),
    }
    if getattr(message, "id", None):
        out["id"] = message.id
    if getattr(message, "name", None):
        out["name"] = message.name
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        out["tool_calls"] = list(tool_calls)
    if getattr(message, "tool_call_id", None):
        out["tool_call_id"] = message.tool_call_id
    return out


def write_transcript(messages: Iterable[Any], suffix: str = "") -> Path:
    """Snapshot ``messages`` to a unique JSONL file and return its path."""
    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    name = f"transcript_{int(time.time())}{('_' + suffix) if suffix else ''}.jsonl"
    path = TRANSCRIPT_DIR / name
    with path.open("w", encoding="utf-8") as f:
        for message in messages:
            f.write(json.dumps(_stringify_message(message), default=str) + "\n")
    return path


def persist_large_tool_result(tool_use_id: str, body: str) -> tuple[Path, str]:
    """Write ``body`` to disk and return ``(path, pointer_text)``.

    The pointer text is small and self-explanatory; we keep a 2 KB preview so
    short tasks can avoid the round-trip of re-reading the file.
    """
    TOOL_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in tool_use_id) or "tool"
    path = TOOL_RESULTS_DIR / f"{safe_id}.txt"
    if not path.exists():
        path.write_text(body, encoding="utf-8")
    preview = body[:2000]
    pointer = (
        "<persisted-output>\n"
        f"  full output spilled to: {path}\n"
        f"  size: {len(body):,} chars\n"
        "  preview (first 2 KB):\n"
        "  ----\n"
        f"{preview}\n"
        "  ----\n"
        "  Use the read_file tool on the path above to read more.\n"
        "</persisted-output>"
    )
    return path, pointer


def should_persist(body: str) -> bool:
    """True when ``body`` is big enough to warrant disk spilling."""
    return len(body) >= settings.persist_tool_result_threshold
