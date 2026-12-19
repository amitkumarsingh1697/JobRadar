"""Application emails published in a posting (domain/contacts.py)."""

from __future__ import annotations

from jobradar.domain.contacts import MAX_CONTACTS, Contact, posted_contacts


def test_hr_mailboxes_come_first_and_are_deduplicated() -> None:
    text = (
        "Questions? info@acme.in. Share your CV at HR@Acme.in or careers@acme.in. "
        "Again: hr@acme.in."
    )
    assert posted_contacts(text) == [
        Contact("hr@acme.in", "hr"),
        Contact("careers@acme.in", "hr"),
        Contact("info@acme.in", "general"),
    ]


def test_mailto_apply_link_counts() -> None:
    assert posted_contacts("", "mailto:talent@acme.in?subject=HR%20Executive") == [
        Contact("talent@acme.in", "hr")
    ]


def test_non_application_addresses_are_skipped() -> None:
    text = (
        "noreply@acme.in no-reply@acme.in privacy@acme.in accommodations@acme.in "
        "legal@acme.in someone@example.com logo@2x.png banner@hero.jpg"
    )
    assert posted_contacts(text) == []


def test_text_without_emails() -> None:
    assert posted_contacts(None) == []
    assert posted_contacts("Apply on our website. Pay: 4 LPA @ Noida") == []


def test_trailing_punctuation_and_cap() -> None:
    assert posted_contacts("Write to recruit@acme.co.in.") == [Contact("recruit@acme.co.in", "hr")]
    many = " ".join(f"hr{i}@acme.in" for i in range(10))
    assert len(posted_contacts(many)) == MAX_CONTACTS
