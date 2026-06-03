"""Runtime introspection routes.

Three GETs that power the right-rail panels:

* ``GET /runtime/crons`` — every registered cron job
  (``CronScheduler.list_jobs()``).
* ``GET /runtime/skills`` — every discoverable skill on disk
  (``skill_registry.scan_skills()``). Re-scans on every call so a
  freshly-added ``skills/<name>/SKILL.md`` shows up without restart.
* ``GET /runtime/mcp`` — per-server tool list. Richer than what
  ``/info`` already returns: the SettingsSheet only needs the count
  but the dedicated panel surfaces each tool's name + description so
  the user knows what an MCP server actually offers.

All three are read-only and cheap. Polling cadences are owned by the
frontend (10 s / on-focus / 30 s respectively).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from backend.config import WORKDIR
from backend.services import cron_scheduler, mcp_registry, skill_registry

router = APIRouter()


@router.get("/runtime/crons")
def list_crons() -> dict[str, Any]:
    """Every registered cron job."""
    jobs = cron_scheduler.get_scheduler().list_jobs()
    return {
        "crons": [
            {
                "id": job.id,
                "cron": job.cron,
                "prompt": job.prompt,
                "recurring": job.recurring,
                "durable": job.durable,
            }
            for job in jobs
        ]
    }


@router.get("/runtime/skills")
def list_skills() -> dict[str, Any]:
    """Every discoverable skill on disk."""
    skills = skill_registry.scan_skills()
    return {
        "skills": [
            {
                "name": s.name,
                "description": s.description,
                # Path relative to the repo root so the field stays
                # stable across machines + matches what the user sees
                # in their editor.
                "path": _relpath(s.path),
            }
            for s in skills.values()
        ]
    }


@router.get("/runtime/mcp")
def list_mcp_servers() -> dict[str, Any]:
    """Per-server tool catalog.

    Returns one entry per configured server with its enabled flag,
    optional discovery error, and the list of tools it currently
    exposes (name + first line of the description).
    """
    registry = mcp_registry.get_registry()
    return {
        "servers": [
            {
                "name": name,
                "enabled": registry.is_enabled(name),
                "error": registry.discovery_error(name),
                "tools": [
                    {
                        "name": tool.name,
                        # Tool descriptions can be multi-paragraph
                        # docstrings; truncate to the first line for
                        # the panel.
                        "description": _first_line(getattr(tool, "description", "")),
                    }
                    for tool in registry.tools_for(name)
                ],
            }
            for name in registry.server_names()
        ]
    }


# --- helpers ----------------------------------------------------------------


def _relpath(path) -> str:
    """Return ``path`` relative to ``WORKDIR`` if possible; absolute fallback."""
    try:
        return str(path.relative_to(WORKDIR))
    except (ValueError, AttributeError):
        return str(path)


def _first_line(text: str) -> str:
    if not text:
        return ""
    line = text.strip().split("\n", 1)[0].strip()
    return line
