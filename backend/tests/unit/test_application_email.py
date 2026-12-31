"""Which addresses count, what the email says, and that the client can only save drafts."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from jobradar.domain.application_email import application_addresses, body_for, subject_for
from jobradar.domain.apply_assist import Contact
from jobradar.infrastructure.gmail import client as gmail_client
from jobradar.infrastructure.gmail.client import GmailApi, GmailError
from jobradar.infrastructure.gmail.oauth import DRAFT_SCOPE, OAuthClient, authorization_url

ME = Contact("Asha Rao", "asha@example.org", "+91 90000 00000", None, {})


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Email your resume to priya.k@acme.in.", ["priya.k@acme.in"]),
        ("Our founder priya.k@acme.in likes tea.", []),
        ("For hiring: hr@acme.in", ["hr@acme.in"]),
        ("Accommodation: accommodations@acme.in. Apply online.", []),
        ("Apply on our site. No-reply@acme.in sends updates.", []),
        ("", []),
    ],
)
def test_only_addresses_the_posting_wants_applications_at(text: str, found: list[str]) -> None:
    assert [a.email for a in application_addresses(text, None, "Acme", ["acme.in"])] == found


def test_a_foreign_address_is_flagged_and_comes_last() -> None:
    text = "Send your CV to acme.jobs@gmail.com or to talent@mail.acme.in."
    own, other = application_addresses(text, None, "Acme", ["acme.in"])
    assert own.email == "talent@mail.acme.in" and own.warning is None
    assert other.warning is not None and "own website domain" in other.warning
    (unknown,) = application_addresses("CV to hr@acme.in", None, "Acme", [])
    assert unknown.warning is not None and "isn't known" in unknown.warning
    # A look-alike domain is not the company's.
    (fake,) = application_addresses("CV to hr@notacme.in", None, "Acme", ["acme.in"])
    assert fake.warning is not None


def test_words_come_only_from_the_job_and_the_profile() -> None:
    assert subject_for("Java\nEngineer", ME, None) == "Application for Java Engineer - Asha Rao"
    assert len(subject_for("x" * 400, ME, None)) <= 200
    body = body_for("Java Engineer", "Acme", ME, None)
    assert body.count("\n\n") == 2 and body.endswith("+91 90000 00000\nasha@example.org")
    letter = {"greeting": "Dear Hiring Team,", "signoff": "Sincerely,",
              "paragraphs": [["Why", {"text": "I build payments."}]]}  # fmt: skip
    assert "I build payments.\n\nMy resume is attached.\n\nSincerely," in body_for(
        "Java Engineer", "Acme", ME, letter
    )


def test_the_gmail_client_saves_drafts_and_cannot_send() -> None:
    calls: list[tuple[str, str, dict[str, object]]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"id": "r123"})

    api = GmailApi(lambda: "t", transport=httpx.MockTransport(reply))
    assert api.save_draft(b"hello") == "r123" and api.save_draft(b"again", "r123") == "r123"
    assert [(m, p.rsplit("/me", 1)[1]) for m, p, _ in calls] == [
        ("POST", "/drafts"), ("PUT", "/drafts/r123")]  # fmt: skip
    message = calls[0][2]["message"]
    assert isinstance(message, dict) and base64.urlsafe_b64decode(message["raw"]) == b"hello"
    for bad in ((b"x" * (6 * 1024 * 1024), None), (b"x", "../messages/send")):
        with pytest.raises(GmailError):
            api.save_draft(*bad)
    assert len(calls) == 2
    source = open(gmail_client.__file__, encoding="utf-8").read()  # noqa: SIM115
    assert "/send" not in source


def test_drafts_scope_is_asked_for_only_on_request() -> None:
    client = OAuthClient("1", "2")
    assert "compose" not in authorization_url(client, "http://x", "s", "c")
    assert DRAFT_SCOPE.rsplit("/", 1)[1] in authorization_url(
        client, "http://x", "s", "c", drafts=True
    )
