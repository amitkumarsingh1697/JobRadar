"""Validation of location and search settings (M3.3c), without a database."""

from __future__ import annotations

from decimal import Decimal

import pytest

from jobradar.application.errors import ValidationFailedError
from jobradar.application.search_prefs import _amount, _location, _search, _window


def test_location_defaults_and_cleaning() -> None:
    loc = _location({"country_code": "in", "city": "  New   Delhi "})
    assert loc == {"country_code": "IN", "city": "New Delhi", "priority": 1, "enabled": True,
                   "arrangements": ["remote", "hybrid", "onsite"], "willing_to_relocate": False,
                   "needs_sponsorship": "unknown", "work_authorized": "unknown"}  # fmt: skip
    assert _location({"country_code": "DE", "city": "   "})["city"] is None
    assert _location({"country_code": "DE", "arrangements": ["onsite", "remote"]})[
        "arrangements"] == ["remote", "onsite"]  # fmt: skip


@pytest.mark.parametrize("item", [
    {}, {"country_code": "IND"}, {"country_code": "1N"}, {"country_code": "IN", "city": 5},
    {"country_code": "IN", "priority": "1"}, {"country_code": "IN", "arrangements": "remote"},
    {"country_code": "IN", "work_authorized": True}, {"country_code": "IN", "extra": 1},
])  # fmt: skip
def test_location_refuses(item: dict[str, object]) -> None:
    with pytest.raises(ValidationFailedError):
        _location(item)


def test_amount_and_window() -> None:
    assert _amount("8000000") == Decimal("8000000.00") and _amount(None) is None
    for bad in ("NaN", "Infinity", 0, -1, "1e13", "abc"):
        with pytest.raises(ValidationFailedError):
            _amount(bad)
    assert _window({"min_offset": 0, "max_offset": 14}) == {"min_offset": 0.0, "max_offset": 14.0}
    for bad_w in ({"min_offset": 0}, {"min_offset": True, "max_offset": 1}, [0, 1]):
        with pytest.raises(ValidationFailedError):
            _window(bad_w)


def test_search_cleaning() -> None:
    out = _search({"salary_floor_currency": "usd", "excluded_locations": ["a", " a ", "b"],
                   "min_relevance": 0, "freshness_max_days": 365})  # fmt: skip
    assert out == {"salary_floor_currency": "USD", "excluded_locations": ["a", "b"],
                   "min_relevance": 0, "freshness_max_days": 365}  # fmt: skip
    with pytest.raises(ValidationFailedError):
        _search({"excluded_locations": ["x"] * 51})
    with pytest.raises(ValidationFailedError):
        _search({"min_relevance": True})
