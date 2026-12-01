"""Versioned prompt files: ``prompts/<task>/v<N>.md`` (ARCHITECTURE.md "Prompt versioning")."""

from __future__ import annotations

from importlib.resources import files

PROMPTS = {"tailor_resume": "v2", "cover_letter": "v2"}


def load(task: str) -> tuple[str, str]:
    """Return (prompt_version, text) for a task, e.g. ("tailor_resume/v1", "...")."""
    version = PROMPTS[task]
    text = (
        files("jobradar.infrastructure.llm")
        .joinpath(f"prompts/{task}/{version}.md")
        .read_text(encoding="utf-8")
    )
    return f"{task}/{version}", text
