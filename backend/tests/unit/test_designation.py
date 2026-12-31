from __future__ import annotations

import pytest

from jobradar.domain import designation


@pytest.mark.parametrize(
    ("text", "core", "level", "job_levels"),
    [
        ("Sr. Java Engineer", "java engineer", "senior", ("senior", "lead")),
        ("Backend Engineer", "backend engineer", None, ()),
        ("Junior Java Developer", "java developer", "junior", ("junior",)),
    ],
)
def test_parse(text: str, core: str, level: str | None, job_levels: tuple[str, ...]) -> None:
    d = designation.parse(text)
    assert (d.core, d.level, d.job_levels) == (core, level, job_levels)
    assert d.families


def test_unknown_titles_still_search_by_their_words() -> None:
    d = designation.parse("Chief Happiness Wizard")
    assert d.phrase == "chief happiness wizard" and d.core
