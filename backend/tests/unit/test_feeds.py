"""JR-P2-08: reading any public job feed without guessing."""

from __future__ import annotations

import pytest

from jobradar.domain.feeds import NotAFeedError, feed_links, looks_like_feed, read_feed

BASE = "https://jobs.example.com/feed"


def rss(*items: str, title: str = "Example jobs", ns: str = "") -> bytes:
    body = "".join(f"<item>{i}</item>" for i in items)
    return (
        f'<?xml version="1.0"?><rss version="2.0" {ns}><channel><title>{title}</title>'
        f"{body}</channel></rss>"
    ).encode()


def item(title: str, link: str = "/job/1", extra: str = "") -> str:
    return f"<title>{title}</title><link>{link}</link>{extra}"


def test_a_company_field_wins_and_details_are_kept() -> None:
    feed = read_feed(
        rss(
            item(
                "Java Engineer", "/job/1",
                "<guid>g1</guid><job_listing:company>Acme</job_listing:company>"
                "<job_listing:location>Pune, India</job_listing:location>"
                "<job_listing:salary>₹40,00,000 per year</job_listing:salary>"
                "<pubDate>Wed, 30 Dec 2026 10:00:00 GMT</pubDate>"
                "<description>&lt;p&gt;Spring &lt;script&gt;x()&lt;/script&gt;Boot&lt;/p&gt;"
                "</description>",
            ),
            ns='xmlns:job_listing="https://example.com/ns"',
        ),
        BASE,
    )  # fmt: skip
    (job,) = feed.items
    assert (feed.style, feed.unreadable, feed.about_jobs) == ("field", 0, True)
    assert (job.title, job.company, job.location) == ("Java Engineer", "Acme", "Pune, India")
    assert job.url == "https://jobs.example.com/job/1" and job.guid == "g1"
    assert job.posted_at is not None and job.posted_at.day == 30
    assert "₹40,00,000" in job.text and "Spring" in job.text and "x()" not in job.text


@pytest.mark.parametrize(
    ("titles", "style", "first"),
    [
        (["Java Engineer at Acme", "Data Analyst at Globex Inc"], "title_at_company",
         ("Java Engineer", "Acme")),
        (["Acme: Java Engineer", "Globex: Data Analyst"], "company_colon_title",
         ("Java Engineer", "Acme")),
    ],
)  # fmt: skip
def test_companies_in_titles(titles: list[str], style: str, first: tuple[str, str]) -> None:
    feed = read_feed(rss(*[item(t, f"/{i}") for i, t in enumerate(titles)]), BASE)
    assert feed.style == style
    assert (feed.items[0].title, feed.items[0].company) == first


def test_an_unnamed_company_is_never_guessed() -> None:
    body = rss(item("Senior Engineer: Payments"), item("Staff Engineer: Search", "/2"))
    feed = read_feed(body, BASE)  # the left side is a role, not a company
    assert feed.style is None and feed.items == () and feed.unreadable == 2 and feed.about_jobs
    named = read_feed(body, BASE, company="Acme")
    assert named.style == "single"
    first = named.items[0]
    assert (first.title, first.company) == ("Senior Engineer: Payments", "Acme")


def test_a_kept_style_rejects_items_that_no_longer_fit() -> None:
    body = rss(item("Java Engineer at Acme"), item("Data Analyst", "/2"))
    feed = read_feed(body, BASE, style="title_at_company")
    assert len(feed.items) == 1 and feed.unreadable == 1


def test_bad_links_and_news_feeds() -> None:
    body = rss(item("Engineer at Acme", "javascript:alert(1)"))
    assert read_feed(body, BASE, style="title_at_company").items == ()
    news = read_feed(rss(item("Our summer party"), item("We raised money", "/2")), BASE)
    assert not news.about_jobs


def test_atom_is_read() -> None:
    body = (
        b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Jobs</title><entry><id>1</id>'
        b'<title>Developer at Acme</title><link href="https://x.example/1"/></entry></feed>'
    )
    assert read_feed(body, BASE).items[0].company == "Acme"


def test_unsafe_or_other_content_is_refused() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "x">]><rss><channel>&a;</channel></rss>'
    for body in (bomb, b"<rss><channel>", b"<html><body>hi</body></html>", b"", b'{"a": 1}'):
        with pytest.raises(NotAFeedError):
            read_feed(body, BASE)
    assert not looks_like_feed(b"<html>") and looks_like_feed(b"\xef\xbb\xbf <?xml?><rss>")


def test_job_feeds_come_first_among_page_links() -> None:
    page = (
        '<link rel="alternate" type="application/rss+xml" href="/blog.xml">'
        '<link rel="alternate" type="application/rss+xml" title="Jobs" href="/open.xml">'
        '<link rel="alternate" hreflang="fr" href="/fr">'
    )
    assert feed_links(page, "https://a.example/x") == [
        "https://a.example/open.xml", "https://a.example/blog.xml"]  # fmt: skip
