"""Skill registry: scan ``skills/<name>/SKILL.md`` and expose them.

A *skill* is a small markdown file the agent can load on demand. The agent
sees only the catalog (one line per skill: name + one-line description) in
its system prompt; the full body is fetched via the ``load_skill`` tool
(Phase 3).

We support YAML-style frontmatter so a SKILL.md can override its name and
description without putting them in the visible body:

    ---
    name: review
    description: Review a pull request
    ---

    # Review a pull request

    ...

Skills without frontmatter are still valid: the directory name becomes the
skill name, and the first non-blank line becomes the description.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from backend.config import SKILLS_DIR


@dataclass(frozen=True)
class Skill:
    """A registered skill. ``content`` is the full SKILL.md (frontmatter stripped)."""

    name: str
    description: str
    content: str
    path: Path


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Return ``(meta, body)``. Frontmatter is YAML-ish ``key: value`` lines."""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, str] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, parts[2].strip()


def _first_non_blank(text: str) -> str:
    for line in text.splitlines():
        line = line.lstrip("#").strip()
        if line:
            return line
    return ""


def scan_skills(skills_dir: Path | None = None) -> dict[str, Skill]:
    """Discover all skills under ``skills_dir`` (default: ``SKILLS_DIR``).

    Re-scans the filesystem every call. Phase 2 doesn't bother caching —
    skills are small, scanning is cheap, and live editing during
    development is more useful than a stale cache.
    """
    base = skills_dir or SKILLS_DIR
    found: dict[str, Skill] = {}
    if not base.exists():
        return found

    for child in sorted(base.iterdir()):
        if not child.is_dir():
            continue
        manifest = child / "SKILL.md"
        if not manifest.exists():
            continue
        try:
            raw = manifest.read_text(encoding="utf-8")
        except OSError:
            continue
        meta, body = _parse_frontmatter(raw)
        name = meta.get("name") or child.name
        description = meta.get("description") or _first_non_blank(body) or name
        found[name] = Skill(name=name, description=description, content=body, path=manifest)
    return found


def render_catalog(skills: dict[str, Skill]) -> str:
    """One ``- name: description`` line per skill, suitable for the system prompt."""
    if not skills:
        return "(no skills found)"
    return "\n".join(f"- {s.name}: {s.description}" for s in skills.values())
