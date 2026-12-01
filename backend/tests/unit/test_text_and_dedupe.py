import pytest

from jobradar.domain.dedupe import CANDIDATE_THRESHOLD, JobFingerprint, similarity
from jobradar.domain.text import html_to_text, normalize_company_name, normalize_title


def test_html_to_text_drops_active_content() -> None:
    text = html_to_text(
        "<p>Hi</p><script>alert(1)</script><style>p{}</style><iframe src=x></iframe>"
    )
    assert text == "Hi"


def test_html_to_text_handles_escaped_html_and_lists() -> None:
    text = html_to_text(
        "&lt;p&gt;Build&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Java&lt;/li&gt;&lt;li&gt;AWS&lt;/li&gt;&lt;/ul&gt;"
    )
    assert text.splitlines() == ["Build", "Java", "AWS"]


@pytest.mark.parametrize("value", [None, "", "   "])
def test_html_to_text_empty(value: str | None) -> None:
    assert html_to_text(value) == ""


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Stripe, Inc.", "stripe"),
        ("ACME Technologies Pvt. Ltd.", "acme"),
        ("Société Générale", "societe generale"),
        ("AT&T", "at and t"),
        ("Inc.", "inc"),
    ],
)
def test_normalize_company_name(name: str, key: str) -> None:
    assert normalize_company_name(name) == key


def test_normalize_title_expands_abbreviations() -> None:
    assert (
        normalize_title("Sr. Backend Eng (Java) - Remote") == "senior backend engineer java remote"
    )


def _fp(title: str, *locations: str, company: str = "acme") -> JobFingerprint:
    return JobFingerprint(company, normalize_title(title), locations)


def test_same_title_same_location_is_candidate() -> None:
    sim = similarity(
        _fp("Senior Backend Engineer (Java)", "Remote - India"),
        _fp("Sr. Backend Engineer - Java", "Remote - India"),
    )
    assert sim.is_candidate and sim.score >= CANDIDATE_THRESHOLD


def test_different_company_never_candidate() -> None:
    sim = similarity(_fp("Engineer", company="a"), _fp("Engineer", company="b"))
    assert sim.score == 0 and not sim.is_candidate


def test_different_locations_are_penalized() -> None:
    sim = similarity(_fp("Backend Engineer", "Berlin"), _fp("Backend Engineer", "Bengaluru"))
    assert not sim.location_overlap and not sim.is_candidate


def test_different_roles_not_candidate() -> None:
    sim = similarity(_fp("Backend Engineer", "Remote"), _fp("Product Designer", "Remote"))
    assert not sim.is_candidate


def test_mojibake_is_repaired_and_clean_text_untouched() -> None:
    from jobradar.domain.text import html_to_text, repair_mojibake

    assert repair_mojibake("What youâ\u0080\u0099ll need") == "What you’ll need"
    assert repair_mojibake("What youâ€™ll need") == "What you’ll need"
    assert repair_mojibake("What youâll need") == "What you’ll need"
    assert repair_mojibake("CafÃ© in São Paulo, ₹ 40 LPA") == "Café in São Paulo, ₹ 40 LPA"
    for clean in ("São Paulo", "pâte", "naïve résumé", "₹", ""):
        assert repair_mojibake(clean) == clean
    assert html_to_text("<p>donâ\u0080\u0099t</p>") == "don’t"
