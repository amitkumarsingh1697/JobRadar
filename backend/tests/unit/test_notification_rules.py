"""Quiet hours and message kinds for delivery settings (M5.2)."""

from __future__ import annotations

from datetime import UTC, datetime, time

import pytest

from jobradar.application.notifications import category, in_quiet_hours, quiet_until


@pytest.mark.parametrize(
    ("local", "start", "end", "quiet"),
    [
        (time(23, 0), time(22, 0), time(7, 0), True),  # across midnight
        (time(6, 59), time(22, 0), time(7, 0), True),
        (time(7, 0), time(22, 0), time(7, 0), False),  # the end is not quiet
        (time(12, 0), time(22, 0), time(7, 0), False),
        (time(13, 30), time(13, 0), time(14, 0), True),  # same-day window
        (time(14, 0), time(13, 0), time(14, 0), False),
        (time(9, 0), time(9, 0), time(9, 0), False),  # empty window
    ],
)
def test_quiet_hours(local: time, start: time, end: time, quiet: bool) -> None:
    assert in_quiet_hours(local, start, end) is quiet


def test_quiet_until_uses_the_users_time_zone() -> None:
    # 17:00 UTC is 22:30 in India: quiet until 07:00 IST = 01:30 UTC next day.
    now = datetime(2026, 12, 13, 17, 0, tzinfo=UTC)
    until = quiet_until(now, "Asia/Kolkata", time(22, 0), time(7, 0))
    assert until == datetime(2026, 12, 14, 1, 30, tzinfo=UTC)
    assert quiet_until(now, "UTC", time(22, 0), time(7, 0)) is None
    assert quiet_until(now, "Not/AZone", time(16, 0), time(18, 0)) == datetime(
        2026, 12, 13, 18, 0, tzinfo=UTC
    )  # an unknown zone falls back to UTC


@pytest.mark.parametrize(
    ("kind", "key", "cat"),
    [
        ("job_alert", "alert:abc", "instant_alert"),
        ("text", "run:1:summary", "source_issue"),
        ("text", "email:1", "application_reminder"),
        ("text", "digest:daily:u:2026-12-13", "daily_digest"),
        ("text", "gmail:expired:1", "account"),
        ("document", "material:1", "account"),
    ],
)
def test_every_message_has_a_kind(kind: str, key: str, cat: str) -> None:
    assert category(kind, key) == cat


def test_digests_are_due_after_their_period_and_eight_in_the_morning() -> None:
    from datetime import timedelta

    from jobradar.application.digests import bands_at_least, is_due

    morning = datetime(2026, 12, 13, 3, 0, tzinfo=UTC)  # 08:30 in India
    night = datetime(2026, 12, 12, 20, 0, tzinfo=UTC)  # 01:30 in India
    assert is_due("daily", None, morning, "Asia/Kolkata")
    assert not is_due("daily", None, night, "Asia/Kolkata")
    assert not is_due("daily", morning - timedelta(hours=20), morning, "Asia/Kolkata")
    assert is_due("daily", morning - timedelta(hours=23, minutes=45), morning, "Asia/Kolkata")
    assert not is_due("weekly", morning - timedelta(days=3), morning, "Asia/Kolkata")
    assert is_due("instant", night - timedelta(hours=1), night, "Asia/Kolkata")  # any hour
    assert not is_due("none", None, morning, "UTC")
    assert bands_at_least("good") == ("strong", "good")
    assert bands_at_least(None) == ()
