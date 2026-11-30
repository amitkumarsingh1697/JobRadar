import pytest

from jobradar.domain.urls import canonical_url, detect_ats, url_hash


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://boards.greenhouse.io/acme/jobs/1001?gh_src=himalayas",
            "https://boards.greenhouse.io/acme/jobs/1001",
        ),
        (
            "HTTP://WWW.Example.com:443/Jobs/1/?utm_source=x&b=2&a=1#apply",
            "https://example.com/Jobs/1?a=1&b=2",
        ),
        (
            "https://example.com/careers?gh_jid=42&ref=linkedin",
            "https://example.com/careers?gh_jid=42",
        ),
        ("https://example.com", "https://example.com/"),
        ("https://example.com:8443/x", "https://example.com:8443/x"),
        ("https://example.com//a///b/", "https://example.com/a/b"),
    ],
)
def test_canonical_url(raw: str, expected: str) -> None:
    assert canonical_url(raw) == expected


def test_url_hash_is_stable_across_tracking_noise() -> None:
    assert url_hash("https://a.io/j/1?utm_medium=x") == url_hash("https://www.a.io/j/1/")
    assert url_hash("https://a.io/j/1") != url_hash("https://a.io/j/2")


@pytest.mark.parametrize(
    ("url", "ats", "token", "fetchable"),
    [
        ("https://boards.greenhouse.io/Stripe/jobs/123", "greenhouse", "stripe", True),
        ("https://job-boards.greenhouse.io/acme/jobs/1", "greenhouse", "acme", True),
        ("https://boards.greenhouse.io/embed/job_board?for=acme", "greenhouse", "acme", True),
        ("https://boards-api.greenhouse.io/v1/boards/acme/jobs", "greenhouse", "acme", True),
        ("https://jobs.lever.co/initech/abc", "lever", "initech", True),
        ("https://jobs.eu.lever.co/initech/abc", "lever", "initech", True),
        ("https://jobs.ashbyhq.com/globex/uuid", "ashby", "globex", True),
        ("https://apply.workable.com/hooli/j/ABC/", "workable", "hooli", True),
        ("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/1", "workday", "acme", False),
        ("https://jobs.smartrecruiters.com/Acme/123", "smartrecruiters", "acme", False),
    ],
)
def test_detect_ats(url: str, ats: str, token: str, fetchable: bool) -> None:
    board = detect_ats(url)
    assert board is not None
    assert (board.ats, board.board_token, board.fetchable) == (ats, token, fetchable)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/careers",
        "https://boards.greenhouse.io/",
        "https://boards.greenhouse.io/embed/job_board",
        "https://evil.greenhouse.io.attacker.com/acme",
        "not a url",
    ],
)
def test_detect_ats_negative(url: str) -> None:
    assert detect_ats(url) is None
