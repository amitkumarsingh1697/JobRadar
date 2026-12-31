"""Which form question a saved answer may answer (JR-P3-01)."""

from __future__ import annotations

import pytest

from jobradar.domain.answers import Answer, option_for, reply_to, topics_of

SAVED = [
    Answer("n", "notice_period", "Notice period", "60 days"),
    Answer("e", "expected_pay", "Expected pay", "₹60 lakh a year"),
    Answer("r", "relocation", "Willing to relocate", "Yes"),
    Answer("a", "work_authorization", "Allowed to work", "Yes", "IN"),
    Answer("s", "sponsorship", "Need visa sponsorship", "No", "IN"),
    Answer("t", "total_experience", "Total experience", "10"),
    Answer("c", None, "Why do you want to work at Acme?", "Because of the payments work."),
]


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("What is your notice period?", "n"),
        ("How soon can you join?", "n"),
        ("Expected CTC (in LPA)", "e"),
        ("What are your salary expectations?", "e"),
        ("Are you willing to relocate to Bengaluru?", "r"),
        ("Are you legally authorized to work in India?", "a"),
        ("Will you now or in the future require sponsorship for work authorization?", "s"),
        ("Are you authorized to work without sponsorship?", "a"),
        ("Total years of experience", "t"),
        ("why do you want to work at ACME", "c"),
    ],
)
def test_clear_questions_get_the_saved_answer(question: str, answer: str) -> None:
    got = reply_to(question, SAVED, ["IN"])
    assert got.answer is not None and got.answer.id == answer


@pytest.mark.parametrize(
    ("question", "countries"),
    [
        ("Are you authorized to work in the US?", ["IN"]),  # the question's country wins
        ("Are you authorized to work in the U.S.?", ["IN"]),
        ("Do you have the right to work in the EU?", ["IN"]),
        ("Are you legally authorized to work in this country?", ["US"]),
        ("Are you legally authorized to work here?", ["IN", "US"]),
        ("Do you require visa sponsorship?", []),
        ("How many years of total experience do you have with Kafka?", ["IN"]),
        ("What is your notice period and expected salary?", ["IN"]),
        ("Why do you want to work at Globex?", ["IN"]),
        ("What is your current CTC?", ["IN"]),  # nothing saved
    ],
)
def test_anything_unclear_stays_blank(question: str, countries: list[str]) -> None:
    got = reply_to(question, SAVED, countries)
    assert got.answer is None and got.note and not got.yours


@pytest.mark.parametrize(
    "question",
    [
        "What gender do you identify as?",
        "Disability status",
        "Are you a protected veteran?",
        "I certify that the information above is true",
        "Do you agree to our privacy policy?",
    ],
)
def test_personal_questions_and_declarations_are_never_answered(question: str) -> None:
    own = Answer("x", None, question, "Yes")  # even when an answer was saved word for word
    got = reply_to(question, [own], ["IN"])
    assert got.answer is None and got.yours


def test_contact_us_is_not_a_country() -> None:
    q = "Are you authorized to work? Contact us with questions"
    got = reply_to(q, SAVED, ["IN"])
    assert got.answer is not None and got.answer.id == "a"


def test_options_must_say_the_same() -> None:
    assert option_for("Yes", ["yes", "No"]) == "yes"
    assert option_for("60 days", ["30 days", "More than 60 days"]) is None
    assert option_for("Yes", ["Yes", "YES!"]) is None  # two would fit
    assert topics_of("Tell us about yourself") == []
