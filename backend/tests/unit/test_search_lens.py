from __future__ import annotations

from typing import Any

import pytest

from jobradar.domain import matching as m
from jobradar.domain import search_lens as sl


def test_no_changes_keep_the_match_weights() -> None:
    lens = sl.Lens()
    assert lens.component_weights() == m.WEIGHTS and not lens.reweighs
    assert lens.relevance_share == pytest.approx(m.RELEVANCE_SHARE)


def test_levels_move_only_their_part() -> None:
    lens = sl.Lens(weights={"leadership": "more", "skills": "less", "preferences": "off"})
    w = lens.component_weights()
    assert w["leadership"] == 2 * m.WEIGHTS["leadership"]
    assert w["core_skills"] == m.WEIGHTS["core_skills"] / 2
    assert w["technical_depth"] == m.WEIGHTS["technical_depth"] / 2
    assert w["role_alignment"] == m.WEIGHTS["role_alignment"]
    assert lens.relevance_share == 1


@pytest.mark.parametrize("raw", [
    "x", {"luck": "more"}, {"skills": "max"}, {"skills": 2},
    {"skills": "off", "role": "off", "experience": "off", "leadership": "off"},
])  # fmt: skip
def test_bad_weights_are_refused(raw: Any) -> None:
    with pytest.raises(sl.LensError):
        sl.clean_weights(raw)


def test_normal_is_not_stored() -> None:
    assert sl.clean_weights({"skills": "normal", "role": "more"}) == {"role": "more"}
    assert sl.clean_weights(None) == {}


def test_focus_names_known_families_and_covers_their_children() -> None:
    assert sl.clean_focus(["java_backend"] * 2) == ["java_backend"]
    for bad in (["wizard"], "java_backend", [1], [str(i) for i in range(13)]):
        with pytest.raises(sl.LensError):
            sl.clean_focus(bad)
    assert sl.families_in(("backend_engineering",)) == ["backend_engineering", "java_backend"]
