"""``load_skill`` — return the full body of a registered skill.

The catalog is rendered into the system prompt by
``PromptAssemblyMiddleware``; this tool is how the agent fetches the
*content* of a skill it decided to use.

We re-scan the skills directory on every call rather than caching, so
edits during development are picked up without restarting. Skills are
small markdown files — this is cheap.
"""

from __future__ import annotations

from langchain_core.tools import tool

from backend.services import skill_registry


@tool
def load_skill(name: str) -> str:
    """Load the full content of a skill by name.

    The catalog of available skills (name + one-line description) is
    listed in the system prompt under "Skills catalog". When one looks
    relevant, call ``load_skill(name)`` to retrieve its body.

    Args:
        name: The skill name as shown in the catalog.
    """
    skills = skill_registry.scan_skills()
    skill = skills.get(name)
    if skill is None:
        if not skills:
            return f"Skill not found: {name!r}. The catalog is empty."
        available = ", ".join(sorted(skills.keys()))
        return f"Skill not found: {name!r}. Available: {available}"
    return skill.content


PHASE3_SKILL_TOOLS = [load_skill]
