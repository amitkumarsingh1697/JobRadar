"""Interim (DEC-10.10) place labels for other postings with the same company and title."""

from __future__ import annotations

from jobradar.domain.postings import NOT_STATED, places_summary, posting_place


def test_place_names_each_location_and_marks_remote_and_unknown() -> None:
    assert posting_place(["Berlin"], "onsite") == "Berlin"
    assert posting_place(["Berlin", "London", "Paris"], "hybrid") == "Berlin / London +1"
    assert posting_place(["India"], "remote") == "Remote (India)"
    assert posting_place([], "remote") == "Remote"
    assert posting_place([], "unknown") == NOT_STATED == "Location not stated"
    assert posting_place(["  ", ""], "onsite") == NOT_STATED
    long = posting_place(["x" * 200], "onsite")
    assert len(long) == 80 and long.endswith("…")


def test_summary_counts_same_place_and_never_drops_postings() -> None:
    assert places_summary([]) == ""
    assert places_summary(["Berlin", "London"]) == "Berlin, London"
    assert places_summary(["Pune", "Pune", "Remote"]) == "Pune ×2, Remote"
    assert places_summary(["A", "B", "C", "D", "D"]) == "A, B, C, +2 more"
    # a capped list still counts every posting
    assert places_summary(["A"], total=5) == "A, +4 more"


def test_summary_length_limit_keeps_the_count() -> None:
    long = ["City " + "y" * 60 + str(i) for i in range(5)]
    text = places_summary(long, max_len=70)
    assert len(text) <= 70 and text.endswith("+4 more")
    assert places_summary(["Berlin", "London"], max_len=70) == "Berlin, London"
    assert places_summary(["A" * 20, "B" * 20, "C" * 20], max_len=30) == "A" * 20 + ", +2 more"
