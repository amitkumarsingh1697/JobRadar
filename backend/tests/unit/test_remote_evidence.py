"""JR-P1-01: soft evidence about who may take a remote job that names no place."""

from __future__ import annotations

import pytest

from jobradar.domain.remote_evidence import remote_evidence


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("We offer a 401(k) match and medical, dental and vision cover.", "hint"),
        (
            "401(k) with match. You must be authorized to work in the United States.",
            "locked",
        ),
        (
            "Colorado pay range: $150k-$180k. Benefits include HSA and 401k.",
            "locked",
        ),
        ("Fully remote, hiring anywhere in India. Pay in INR.", "open"),
        (
            "You'll overlap with IST mornings. 401(k) for US staff; must hold US work authorization.",
            "open",
        ),
        ("Remote. Great team, interesting problems.", "none"),
        ("You must have the right to work in the UK. Pension auto-enrolment.", "hint"),
        ("", "none"),
    ],
)
def test_verdicts(text: str, verdict: str) -> None:
    assert remote_evidence(text).verdict == verdict


def test_categories_are_reported_sorted() -> None:
    ev = remote_evidence("Title", None, "W-2 only. E-Verify employer. 401k.")
    assert ev.negative == ("us_authorization", "us_benefits")
    assert ev.to_json() == {"negative": ["us_authorization", "us_benefits"], "positive": []}


def test_numbers_that_look_like_forms_are_ignored() -> None:
    # "W2 3XY" (a UK postcode) is not the US W-2 form; nothing else signals a lock.
    assert remote_evidence("Office near W2 3XY, London").negative == ()
