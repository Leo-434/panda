"""Long-term memory backed by ``MEMORY.md``.

The memory file is **source-controlled** — it's curated by humans, not
the agent. The middleware in ``backend.middleware.prompt_assembly`` reads
this file each turn and injects the body into the system prompt.

A future phase may add a ``remember`` tool that appends bullets here, but
the contract stays the same: a single markdown file under ``.memory/``.
"""

from __future__ import annotations

from backend.config import MEMORY_DIR, MEMORY_INDEX

# Cap how much memory we'll inject. ``code.py`` used 2 KB; we keep the same
# budget so the system prompt cannot grow unboundedly.
MAX_MEMORY_BYTES = 2_000


def read_memory() -> str:
    """Return the trimmed memory body, or an empty string if absent.

    Returns at most ``MAX_MEMORY_BYTES`` characters. Errors (file deleted
    mid-read, permission denied, ...) collapse to ``""`` — the agent
    should never crash because memory is unavailable.
    """
    if not MEMORY_INDEX.exists():
        return ""
    try:
        text = MEMORY_INDEX.read_text(encoding="utf-8")
    except OSError:
        return ""
    return text[:MAX_MEMORY_BYTES]


def write_memory(content: str) -> None:
    """Overwrite the memory file. Used by tests; the agent does not call this."""
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    MEMORY_INDEX.write_text(content, encoding="utf-8")
