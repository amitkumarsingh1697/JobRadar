"""Gmail: encrypted connection, read-only sync, matching to tracked jobs, owner review.

Nothing here talks to Google. FakeOAuth and FakeMail stand in for the token endpoint and
the Gmail API. Every message is SYNTHETIC.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage as MimeMessage
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.gmail import GmailService, GmailSetupError, build_query
from jobradar.application.worker import Worker, wait_for
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Settings
from jobradar.infrastructure.crypto import DataKey, DataKeyError
from jobradar.infrastructure.db.models import (
    AuditEvent,
    EmailMessage,
    GmailAccount,
    Notification,
)
from jobradar.infrastructure.gmail.client import GmailError, MessageRef, RawMessage
from jobradar.infrastructure.gmail.oauth import DRAFT_SCOPE, SCOPE, OAuthClient, OAuthError, Tokens
from jobradar.interfaces.telegram.handlers import Dispatcher
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns

# A personal-edition feature (EDITIONS.md): runs as self_hosted in every CI leg.
pytestmark = [pytest.mark.integration, pytest.mark.personal]
CLI = Actor.cli()
TG = Actor(ActorKind.TELEGRAM, "5550001")
KEY = DataKey(b"k" * 32)
CLIENT = OAuthClient(
    "123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com",
    "GOCSPX-synthetic-secret-000",
)
REFRESH = "1//synthetic-refresh-token-abc"
ACCESS = "ya29.synthetic-access"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


class FakeOAuth:
    scopes: tuple[str, ...] = (SCOPE,)
    refresh_token: str | None = REFRESH
    fail_refresh: OAuthError | None = None

    def __init__(self) -> None:
        self.revoked: list[str] = []

    def exchange(self, client: OAuthClient, code: str, redirect_uri: str, verifier: str) -> Tokens:
        if code == "bad":
            raise OAuthError("Google refused the request (invalid_grant).", code="invalid_grant")
        return Tokens(ACCESS, 3600, self.refresh_token, self.scopes)

    def refresh(self, client: OAuthClient, refresh_token: str) -> Tokens:
        assert refresh_token == REFRESH and client == CLIENT
        if self.fail_refresh:
            raise self.fail_refresh
        return Tokens(ACCESS, 3600, None, (SCOPE,))

    def revoke(self, token: str) -> bool:
        FakeOAuthState.revoked.append(token)
        return True

    def close(self) -> None:
        pass


class FakeOAuthState:
    revoked: list[str] = []  # noqa: RUF012


class FakeMail:
    """A tiny mailbox. ``queries`` records every search the service makes."""

    def __init__(self) -> None:
        self.messages: dict[str, RawMessage] = {}
        self.queries: list[str] = []
        self.downloads: list[str] = []
        self.label_list = [{"id": "Label_7", "name": "Jobs"}]
        self.fail: GmailError | None = None
        self.address = "owner@example.com"
        self.drafts: dict[str, bytes] = {}

    def add(self, mid: str, raw: bytes, *, thread: str | None = None, at: datetime = NOW) -> None:
        self.messages[mid] = RawMessage(
            mid, thread or f"t-{mid}", int(at.timestamp() * 1000), ("INBOX",), raw, len(raw)
        )

    def profile(self) -> dict[str, Any]:
        return {"emailAddress": self.address}

    def labels(self) -> list[dict[str, Any]]:
        return self.label_list

    def list_messages(self, query: str, *, label_ids: list[str] | None = None,
                      max_results: int = 100, page_token: str | None = None,
                      ) -> tuple[list[MessageRef], str | None]:  # fmt: skip
        if self.fail:
            raise self.fail
        self.queries.append(query + (f" label={label_ids}" if label_ids else ""))
        ids = sorted(self.messages)
        start = int(page_token or 0)
        page = ids[start : start + min(max_results, 2)]  # tiny pages to exercise paging
        nxt = str(start + 2) if start + 2 < len(ids) else None
        return [MessageRef(i, self.messages[i].thread_id) for i in page], nxt

    def get_raw(self, message_id: str) -> RawMessage:
        self.downloads.append(message_id)
        return self.messages[message_id]

    def save_draft(self, raw: bytes, draft_id: str | None = None) -> str:
        if self.fail:
            raise self.fail
        if draft_id is not None and draft_id not in self.drafts:
            raise GmailError(404, "NOT_FOUND")
        draft_id = draft_id or f"r-{len(self.drafts) + 1}"
        self.drafts[draft_id] = raw
        return draft_id

    def close(self) -> None:
        pass


def mime(subject: str, body: str, sender: str = "Acme Hiring Team <jobs@acme-synthetic.com>",
         html: str | None = None) -> bytes:  # fmt: skip
    msg = MimeMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, "owner@example.com", subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg.as_bytes()


@pytest.fixture
def mail() -> FakeMail:
    FakeOAuthState.revoked = []
    FakeOAuth.scopes, FakeOAuth.refresh_token, FakeOAuth.fail_refresh = (SCOPE,), REFRESH, None
    return FakeMail()


@pytest.fixture
def svc(
    sessions: sessionmaker[Session], migrated: str, tmp_path: Path, mail: FakeMail
) -> Iterator[Services]:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False)  # type: ignore[arg-type]
    base = build_services(settings)
    gmail = GmailService(
        sessions, lambda: KEY, FakeOAuth, lambda token: mail, base.tracker, clock=lambda: NOW
    )  # type: ignore[arg-type]
    worker = Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), base.schedules,  # type: ignore[arg-type]
        gmail=gmail, on_mail_synced=base.notifications.mail_synced,
    )  # fmt: skip
    services = dataclasses.replace(base, gmail=gmail, worker=worker)
    yield services
    worker.stop(wait=True)


def connect(svc: Services) -> None:
    svc.gmail.connect(CLI, CLIENT, "code", "http://127.0.0.1:1/", "verifier")


def tracked_job(svc: Services, company: str, title: str, *, domain: str | None = None,
                status: str = "applied") -> str:  # fmt: skip
    result = svc.intake.from_text(
        CLI, title=title, company=company, location="Remote",
        text="Remote role open to India. Java, Spring Boot, 8+ years.",
        url=f"https://careers.example/{company}/{title}".replace(" ", "-"),
    )  # fmt: skip
    job_id = str(result.job_id)
    svc.tracker.set_status(CLI, job_id, status)
    if domain:
        with svc.tracker._sessions.begin() as session:  # test-only shortcut
            session.execute(
                text("UPDATE employer SET domain = :d WHERE id = (SELECT company_id FROM job "
                     "WHERE id = :j)"), {"d": domain, "j": job_id},
            )  # fmt: skip
    return job_id


# --------------------------------------------------------------- connection


def test_connect_stores_only_ciphertext(svc: Services, sessions: sessionmaker[Session]) -> None:
    connect(svc)
    st = svc.gmail.status()
    assert (st.status, st.email) == ("connected", "owner@example.com")
    assert st.fingerprint and len(st.fingerprint) == 8
    with sessions() as session:
        row = session.get(GmailAccount, 1)
        assert row is not None and row.token_ciphertext and row.client_ciphertext
        blob = row.token_ciphertext + row.client_ciphertext
        assert REFRESH.encode() not in blob and CLIENT.client_secret.encode() not in blob
        dump = str(session.execute(text("SELECT * FROM gmail_account")).all())
        audit = str(session.scalars(select(AuditEvent.details)).all())
    for secret in (REFRESH, CLIENT.client_secret, ACCESS):
        assert secret not in dump and secret not in audit and secret not in repr(st)


def test_reconnect_can_reuse_the_stored_client(
    svc: Services, sessions: sessionmaker[Session]
) -> None:
    # The connect message says the client file may be deleted: a reconnect then
    # (expired "Testing" sign-in) must not need it again.
    assert svc.gmail.stored_client() is None
    connect(svc)
    assert svc.gmail.stored_client() == CLIENT

    def no_key() -> DataKey:
        raise DataKeyError("no key")

    gmail = GmailService(sessions, no_key, FakeOAuth, lambda t: FakeMail(), svc.tracker)  # type: ignore[arg-type]
    assert gmail.stored_client() is None


@pytest.mark.parametrize("actor", [TG, Actor(ActorKind.SCHEDULER, "s")])
def test_connect_only_from_the_computer(svc: Services, actor: Actor) -> None:
    with pytest.raises(ValidationFailedError, match="only on the computer"):
        svc.gmail.connect(actor, CLIENT, "code", "http://127.0.0.1:1/", "v")


def test_connect_refuses_without_read_scope_and_revokes(svc: Services) -> None:
    FakeOAuth.scopes = ("openid",)
    with pytest.raises(GmailSetupError, match="Read-only"):
        connect(svc)
    assert FakeOAuthState.revoked == [REFRESH]
    assert svc.gmail.status().status == "not_configured"


def test_connect_refuses_broader_gmail_access_and_revokes(svc: Services) -> None:
    FakeOAuth.scopes = (SCOPE, "https://www.googleapis.com/auth/gmail.modify")
    with pytest.raises(GmailSetupError, match="more access than asked for"):
        connect(svc)
    assert FakeOAuthState.revoked == [REFRESH]


def test_connect_without_refresh_token_or_with_bad_code(svc: Services) -> None:
    FakeOAuth.refresh_token = None
    with pytest.raises(GmailSetupError, match="refresh token"):
        connect(svc)
    FakeOAuth.refresh_token = REFRESH
    with pytest.raises(GmailSetupError, match="invalid_grant"):
        svc.gmail.connect(CLI, CLIENT, "bad", "http://127.0.0.1:1/", "v")


def test_connect_without_data_key(svc: Services, sessions: sessionmaker[Session]) -> None:
    def no_key() -> DataKey:
        raise DataKeyError("No data key. Run 'jobradar secrets init'.")

    gmail = GmailService(sessions, no_key, FakeOAuth, lambda t: FakeMail(), svc.tracker)  # type: ignore[arg-type]
    with pytest.raises(GmailSetupError, match="secrets init"):
        gmail.connect(CLI, CLIENT, "code", "http://127.0.0.1:1/", "v")


def test_disconnect_revokes_and_wipes(svc: Services, sessions: sessionmaker[Session]) -> None:
    connect(svc)
    st = svc.gmail.disconnect(CLI)
    assert st.status == "disconnected" and st.fingerprint is None
    assert FakeOAuthState.revoked == [REFRESH]
    with sessions() as session:
        row = session.get(GmailAccount, 1)
        assert row is not None and row.token_ciphertext is None and row.client_ciphertext is None
    with pytest.raises(GmailSetupError, match="not connected"):
        svc.gmail.sync(CLI)


def test_sync_before_connect_is_a_clear_error(svc: Services) -> None:
    with pytest.raises(GmailSetupError, match="gmail connect"):
        svc.gmail.sync(CLI)


def test_expired_sign_in_marks_the_account(svc: Services) -> None:
    connect(svc)
    FakeOAuth.fail_refresh = OAuthError("Connect Gmail again.", code="invalid_grant")
    with pytest.raises(GmailSetupError, match="again"):
        svc.gmail.sync(CLI)
    assert svc.gmail.status().status == "invalid_grant"


def test_gmail_outage_is_unreachable_not_fatal(svc: Services, mail: FakeMail) -> None:
    connect(svc)
    mail.fail = GmailError(503, "UNAVAILABLE")
    with pytest.raises(GmailSetupError, match="503"):
        svc.gmail.sync(CLI)
    assert svc.gmail.status().status == "unreachable"
    assert svc.gmail.is_connected()  # so the scheduled sync tries again by itself
    mail.fail = None
    svc.gmail.sync(CLI)
    assert svc.gmail.status().status == "connected"


def test_a_sync_after_a_gap_reads_further_than_the_usual_limit(
    svc: Services, mail: FakeMail, sessions: sessionmaker[Session]
) -> None:
    connect(svc)
    for i in range(6):
        mail.add(f"g{i}", mime(f"Interview invitation {i}", "x"))
    assert svc.gmail.sync(CLI, max_messages=2).listed == 2
    with sessions.begin() as session:
        session.execute(text("UPDATE gmail_account SET last_sync_at = :at"),
                        {"at": NOW - timedelta(days=9)})  # fmt: skip
    assert svc.gmail.sync(CLI, max_messages=2).listed == 6


# ------------------------------------------------------------------- filters


def test_filters_validate_and_shape_the_query(svc: Services, mail: FakeMail) -> None:
    st = svc.gmail.set_filters(CLI, senders=["Alerts@Example.com", "jobs.example", ""],
                               lookback_days=10)  # fmt: skip
    assert st.filters["senders"] == ["alerts@example.com", "jobs.example"]
    for bad in (["no-dot"], ['x"@y.com'], ["a b@c.com"], ["x" * 300 + ".com"]):
        with pytest.raises(ValidationFailedError):
            svc.gmail.set_filters(CLI, senders=bad)
    with pytest.raises(ValidationFailedError):
        svc.gmail.set_filters(CLI, lookback_days=0)
    with pytest.raises(ValidationFailedError):
        svc.gmail.set_filters(CLI, label='Jobs" OR in:anywhere')
    with pytest.raises(ValidationFailedError, match="only on the computer"):
        svc.gmail.set_filters(TG, lookback_days=5)
    connect(svc)
    svc.gmail.sync(CLI)
    query = mail.queries[0]
    assert f"after:{int((NOW - timedelta(days=10)).timestamp())}" in query
    assert "jobs.example" in query and "linkedin.com" in query and "greenhouse.io" in query
    assert "-in:spam" in query and "smaller:5M" in query


def test_label_filter_limits_the_sync(svc: Services, mail: FakeMail) -> None:
    connect(svc)
    svc.gmail.set_filters(CLI, label="jobs")
    svc.gmail.sync(CLI)
    assert mail.queries[-1].endswith("label=['Label_7']") and "from:(" not in mail.queries[-1]
    svc.gmail.set_filters(CLI, label="Missing")
    with pytest.raises(ValidationFailedError, match="No Gmail label"):
        svc.gmail.sync(CLI)


def test_build_query_has_no_owner_controlled_operators() -> None:
    q = build_query({"senders": ["a.example"], "label": None}, since=NOW)
    assert q.startswith(f"after:{int(NOW.timestamp())} ")


# ---------------------------------------------------------------------- sync


def test_sync_stores_job_mail_and_only_ids_of_other_mail(
    svc: Services, mail: FakeMail, sessions: sessionmaker[Session]
) -> None:
    connect(svc)
    mail.add("m1", mime("Thank you for applying to Acme", "We received your application."))
    mail.add("m2", mime("Your parcel shipped", "Track it at 98765 43210", sender="a@shop.example"))
    mail.add(
        "m3",
        mime(
            "New jobs for you",
            "x",
            sender="Jobs <alerts@naukri.com>",
            html='<a href="https://www.naukri.com/job-listings-1">Java Tech Lead</a>',
        ),
    )
    mail.add("m4", b"\x00 not an email")
    result = svc.gmail.sync(CLI)
    assert (result.listed, result.downloaded, result.stored) == (4, 4, 2)
    assert result.by_kind["other"] == 2 and result.by_kind["job_alert"] == 1
    with sessions() as session:
        other = session.scalar(select(EmailMessage).where(EmailMessage.provider_id == "m2"))
        assert other is not None and other.kind == "other"
        assert other.subject == "" and other.sender_address == "" and other.excerpt is None
    alert = next(e for e in svc.gmail.messages() if e.kind == "job_alert")
    assert [(x["title"], x["url"]) for x in alert.leads] == [
        ("Java Tech Lead", "https://www.naukri.com/job-listings-1")
    ]
    # Second sync: nothing is downloaded again.
    mail.downloads.clear()
    again = svc.gmail.sync(CLI)
    assert again.stored == 0 and again.skipped_known == 4 and mail.downloads == []


def test_sync_never_fetches_alert_links(svc: Services, mail: FakeMail) -> None:
    """The service only reads mail; leads on restricted sites are stored, never opened."""
    connect(svc)
    mail.add(
        "m1",
        mime(
            "Job alert",
            "x",
            sender="x@linkedin.com",
            html='<a href="https://www.linkedin.com/jobs/view/1">Staff Engineer</a>',
        ),
    )
    svc.gmail.sync(CLI)  # the fake fetcher in build_services would raise on any network use
    assert svc.gmail.messages(kind="job_alert")[0].leads[0]["title"] == "Staff Engineer"


def test_excerpt_is_redacted_and_purged_after_30_days(
    svc: Services, mail: FakeMail, sessions: sessionmaker[Session]
) -> None:
    connect(svc)
    mail.add(
        "old", mime("Interview invitation", "Call +91 98765 43210"), at=NOW - timedelta(days=31)
    )
    mail.add("new", mime("Interview invitation", "Mail hr@acme-synthetic.com"), at=NOW)
    svc.gmail.set_filters(CLI, lookback_days=60)
    result = svc.gmail.sync(CLI)
    assert result.purged_excerpts == 1
    with sessions() as session:
        rows = {r.provider_id: r for r in session.scalars(select(EmailMessage))}
    assert rows["old"].excerpt is None and rows["old"].excerpt_purged_at is not None
    assert rows["new"].excerpt and "hr@acme" not in rows["new"].excerpt


# ------------------------------------------------------------------ matching


def test_reply_matches_the_tracked_job_by_sender_domain(svc: Services, mail: FakeMail) -> None:
    job = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    connect(svc)
    mail.add("r1", mime("Interview invitation", "Please share your availability."))
    result = svc.gmail.sync(CLI)
    # one job, high confidence, moving forward: applied automatically (JR-P1-02)
    assert result.to_review == 0
    (e,) = svc.gmail.messages()
    assert e.job_id == job and e.suggested_status == "interview" and e.review_state == "auto"
    assert (e.auto_status, e.previous_status, e.view) == ("interview", "applied", "action")
    assert e.match_reason and "acme-synthetic.com" in e.match_reason
    assert svc.tracker.get(job).status == "interview"


def test_reply_matches_by_company_name_from_an_ats(svc: Services, mail: FakeMail) -> None:
    job = tracked_job(svc, "Globex", "Backend Engineer")
    connect(svc)
    mail.add("r1", mime("Update on your application", "Unfortunately we are not moving forward.",
                        sender="Globex <no-reply@greenhouse.io>"))  # fmt: skip
    svc.gmail.sync(CLI)
    (e,) = svc.gmail.messages()
    assert (e.kind, e.job_id, e.suggested_status) == ("rejection", job, "rejected")


def test_two_tracked_jobs_need_the_title_or_the_owner(svc: Services, mail: FakeMail) -> None:
    a = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    tracked_job(svc, "Acme", "Engineering Manager", domain="acme-synthetic.com")
    connect(svc)
    mail.add("r1", mime("Interview invitation", "Hi"))
    mail.add("r2", mime("Interview for the Senior Java Engineer role", "Hi"))
    svc.gmail.sync(CLI)
    by_subject = {e.subject: e for e in svc.gmail.messages()}
    vague = by_subject["Interview invitation"]
    assert vague.job_id is None and vague.company_name == "Acme"
    assert by_subject["Interview for the Senior Java Engineer role"].job_id == a


def test_later_mail_in_the_same_thread_inherits_the_job(svc: Services, mail: FakeMail) -> None:
    job = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    connect(svc)
    mail.add("r1", mime("Thank you for applying to Acme", "Received."), thread="T9",
             at=NOW - timedelta(hours=2))  # fmt: skip
    svc.gmail.sync(CLI)
    mail.add("r2", mime("Re: your application", "Unfortunately we will not be moving forward.",
                        sender="Recruiter <someone@gmail.example>"), thread="T9")  # fmt: skip
    svc.gmail.sync(CLI)
    rejection = next(e for e in svc.gmail.messages() if e.kind == "rejection")
    assert rejection.job_id == job and rejection.match_reason == "same email thread"


def test_no_review_when_the_tracker_already_agrees(svc: Services, mail: FakeMail) -> None:
    tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com", status="applied")
    connect(svc)
    mail.add("r1", mime("Thank you for applying to Acme", "We have received your application."))
    assert svc.gmail.sync(CLI).to_review == 0
    assert svc.gmail.messages()[0].review_state == "none"


def test_unknown_company_stays_unmatched(svc: Services, mail: FakeMail) -> None:
    connect(svc)
    mail.add("r1", mime("Interview invitation", "x", sender="HR <hr@nobody.example>"))
    svc.gmail.sync(CLI)
    e = svc.gmail.messages()[0]
    assert e.job_id is None and e.company_id is None and e.review_state == "pending"


# -------------------------------------------------------------------- review


def test_accept_applies_the_status_once(svc: Services, mail: FakeMail,
                                         sessions: sessionmaker[Session]) -> None:  # fmt: skip
    job = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    connect(svc)
    mail.add("r1", mime("Interview invitation", "x"))
    svc.gmail.sync(CLI)
    e = svc.gmail.messages()[0]
    view = svc.gmail.accept(TG, e.id)
    assert view.review_state == "accepted" and svc.tracker.get(job).status == "interview"
    svc.gmail.accept(TG, e.id)  # a double tap changes nothing
    with sessions() as session:
        n = session.scalar(text("SELECT count(*) FROM application_event WHERE job_id = :j "
                                "AND to_status = 'interview'"), {"j": job})  # fmt: skip
    assert n == 1


def test_accept_unmatched_needs_a_job_then_works(svc: Services, mail: FakeMail) -> None:
    job = tracked_job(svc, "Initech", "Platform Engineer")
    connect(svc)
    mail.add("r1", mime("Interview invitation", "x", sender="HR <hr@nobody.example>"))
    svc.gmail.sync(CLI)
    e = svc.gmail.messages()[0]
    with pytest.raises(ValidationFailedError, match="not matched"):
        svc.gmail.accept(CLI, e.id)
    view = svc.gmail.accept(CLI, e.id[:8], job_ref=job[:8], status="assessment")
    assert view.job_id == job and view.match_reason == "chosen by owner"
    assert svc.tracker.get(job).status == "assessment"
    with pytest.raises(ValidationFailedError):
        svc.gmail.accept(CLI, e.id, job_ref=job, status="hired")


def test_dismiss_and_unknown_ids(svc: Services, mail: FakeMail) -> None:
    connect(svc)
    mail.add("r1", mime("Interview invitation", "x", sender="HR <hr@nobody.example>"))
    svc.gmail.sync(CLI)
    e = svc.gmail.messages(review="pending")[0]
    assert svc.gmail.dismiss(CLI, e.id).review_state == "dismissed"
    assert svc.gmail.messages(review="pending") == []
    with pytest.raises(NotFoundError):
        svc.gmail.get("abcdef12")
    for bad in ("", "xyz", "'; DROP TABLE job; --"):
        with pytest.raises(ValidationFailedError):
            svc.gmail.get(bad)
    with pytest.raises(ValidationFailedError):
        svc.gmail.messages(kind="nonsense")


# ------------------------------------------------- Telegram, outbox, scheduler


def test_review_is_offered_on_telegram_once_and_buttons_work(
    svc: Services, mail: FakeMail, sessions: sessionmaker[Session]
) -> None:
    job = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    connect(svc)
    # found in the body only: medium confidence, so it waits for you (JR-P1-02)
    mail.add("r1", mime("Next steps", "We'd like to invite you to an interview call."))
    task = svc.worker.sync_mail_now(CLI)
    assert wait_for(svc.worker, task.id, 10).status == "succeeded"
    assert svc.notifications.mail_synced() == 0  # already queued by the worker hook
    with sessions() as session:
        note = session.scalar(select(Notification).where(Notification.kind == "text"))
    assert note is not None and "Interview from Acme" in note.payload["text"]
    data = note.payload["buttons"][0][0]["callback_data"]
    assert data.startswith("em:") and data.endswith(":a") and len(data) <= 64
    dispatcher = Dispatcher(svc)
    from jobradar.interfaces.telegram.handlers import _Ctx

    ctx = _Ctx(1, 5550001, TG)
    assert dispatcher._button(ctx, data, "tg:1").endswith("interview")
    assert svc.tracker.get(job).status == "interview"
    with pytest.raises(ValidationFailedError):
        dispatcher._button(ctx, "em:nothex:a", "tg:2")
    assert dispatcher._button(ctx, "em:" + "0" * 32 + ":x", "tg:3") == (
        "This button is no longer valid."
    )


def test_telegram_commands_list_and_act(svc: Services, mail: FakeMail) -> None:
    from jobradar.interfaces.telegram.handlers import _Ctx

    tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    connect(svc)
    mail.add("r1", mime("Next steps", "We'd like to invite you to an interview call."))
    svc.gmail.sync(CLI)
    d = Dispatcher(svc)
    ctx = _Ctx(1, 5550001, TG)
    d._emails(ctx, "review")
    assert "interview · Acme · to review" in ctx.out[-1].text
    eid = svc.gmail.messages()[0].id[:8]
    d._email(ctx, eid)
    assert "Subject: Next steps" in ctx.out[-1].text
    d._email(ctx, f"{eid} no")
    assert ctx.out[-1].text == "Dismissed."
    d._gmail(ctx, "")
    assert "Gmail: connected (owner@example.com)" in ctx.out[-1].text
    with pytest.raises(ValidationFailedError):
        d._email(ctx, f"{eid} maybe")


def test_scheduled_sync_is_idle_until_connected(svc: Services, mail: FakeMail,
                                                sessions: sessionmaker[Session]) -> None:  # fmt: skip
    sched_id = svc.schedules.create(CLI, "Gmail sync", "gmail_sync", "20 * * * *").id
    with sessions.begin() as session:
        session.execute(text("UPDATE schedule SET enabled = (kind = 'gmail_sync'), "
                             "next_run_at = now() - interval '1 minute'"))  # fmt: skip
    assert svc.worker.tick() == 0  # not connected: nothing runs, nothing is recorded
    assert svc.schedules.events(sched_id) == []
    connect(svc)
    mail.add("r1", mime("Interview invitation", "x"))
    with sessions.begin() as session:
        session.execute(text("UPDATE schedule SET next_run_at = now() - interval '1 minute' "
                             "WHERE kind = 'gmail_sync'"))  # fmt: skip
    assert svc.worker.tick() == 1
    deadline = datetime.now(UTC) + timedelta(seconds=10)
    while not svc.schedules.events(sched_id) and datetime.now(UTC) < deadline:
        import time

        time.sleep(0.05)
    event = svc.schedules.events(sched_id)[0]
    assert event.kind == "fired" and "1 new job emails" in (event.detail or "")


def test_schedule_option_validation(svc: Services) -> None:
    with pytest.raises(ValidationFailedError, match="max_messages"):
        svc.schedules.create(CLI, "Mail", "gmail_sync", "hourly", params={"max_messages": 0})  # fmt: skip
    with pytest.raises(ValidationFailedError, match="unknown schedule option"):
        svc.schedules.create(CLI, "Mail", "gmail_sync", "hourly", params={"sources": ["x"]})  # fmt: skip


def test_expired_sign_in_alerts_the_owner_once(
    svc: Services, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    from jobradar.application.schedules import DueSchedule
    from jobradar.infrastructure.gmail.oauth import OAuthError

    connect(svc)
    expired = OAuthError("Google refused the request (invalid_grant).", code="invalid_grant")
    monkeypatch.setattr(FakeOAuth, "fail_refresh", expired)
    alerts: list[tuple[str, str]] = []
    worker = Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), svc.schedules,  # type: ignore[arg-type]
        gmail=svc.gmail, alert=lambda k, m: alerts.append((k, m)),
    )  # fmt: skip
    sched = svc.schedules.create(CLI, "Gmail sync", "gmail_sync", "20 * * * *")
    try:
        worker._sync_mail(DueSchedule(sched.id, "Gmail sync", "gmail_sync", {}, timedelta(0)), None)
    finally:
        worker.stop(wait=True)
    assert svc.gmail.status().status == "invalid_grant"
    assert svc.schedules.events(sched.id)[0].kind == "failed"
    assert len(alerts) == 1 and "jobradar gmail connect" in alerts[0][1]
    assert alerts[0][0].startswith("gmail-expired:")


def test_reclassify_withdraws_wrong_suggestions_and_keeps_decisions(
    svc: Services, mail: FakeMail, sessions: sessionmaker[Session]
) -> None:
    connect(svc)
    newsletter = MimeMessage()
    newsletter["From"], newsletter["Subject"] = "Writer <writer@substack.com>", "Remote jobs"
    newsletter["List-Unsubscribe"] = "<https://substack.com/u>"
    newsletter.set_content("Tips for your next video interview")
    mail.add("n1", newsletter.as_bytes())
    mail.add("n2", newsletter.as_bytes())
    mail.add("c1", mime("Re: Missed message from Acme Synthetic?", "x",
                        sender="Priya Recruiter <voila@alerts.cutshort.io>",
                        html="<table><tr><td>Senior Backend Engineer</td></tr><tr><td>at Acme "
                             "Synthetic via Acme</td></tr><tr><td>Pune</td></tr></table>"))  # fmt: skip
    rows = [  # as the old rules stored them
        ("n1", "interview", "pending", "interview"),
        ("n2", "interview", "dismissed", "interview"),
        ("c1", "job_alert", "none", None),
    ]
    with sessions.begin() as session:
        for pid, kind, state, suggested in rows:
            session.add(EmailMessage(
                account_id=1, provider_id=pid, thread_id=pid, received_at=NOW, kind=kind, confidence="low",
                evidence=["old"], review_state=state, suggested_status=suggested,
                sender_name="Priya Recruiter", sender_address="x@y.example",
                sender_domain="alerts.cutshort.io" if pid == "c1" else "substack.com",
                subject="s", excerpt="e",
            ))  # fmt: skip
    result = svc.gmail.reclassify(CLI)
    assert (result.checked, result.withdrawn, result.became_other) == (2, 1, 1)
    with sessions() as session:
        by_id = {m.provider_id: m for m in session.scalars(select(EmailMessage))}
    assert by_id["n1"].kind == "promotional" and by_id["n1"].review_state == "none"
    assert by_id["n1"].subject == "" and by_id["n1"].excerpt is None
    assert by_id["n2"].kind == "interview" and by_id["n2"].review_state == "dismissed"  # kept
    alert = by_id["c1"]
    assert alert.sender_name == "" and alert.platform == "Cutshort"
    assert alert.leads[0]["title"] == "Senior Backend Engineer"
    assert alert.leads[0]["company"] == "Acme Synthetic"


def test_job_board_recruiter_names_are_not_stored(svc: Services, mail: FakeMail) -> None:
    connect(svc)
    mail.add("r1", mime("Re: Missed message from Acme Synthetic?", "You have a message",
                        sender="Priya Recruiter <voila@alerts.cutshort.io>"))  # fmt: skip
    svc.gmail.sync(CLI)
    [msg] = [m for m in svc.gmail.messages() if m.kind != "other"]
    assert "Priya" not in msg.sender


# ------------------------------------------------------------ routing (JR-P1-02)


def test_undo_puts_the_tracker_back_and_asks_you(svc: Services, mail: FakeMail) -> None:
    job = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com")
    connect(svc)
    mail.add("r1", mime("We regret to inform you", "Thank you for your time."))
    svc.gmail.sync(CLI)
    (e,) = svc.gmail.messages()
    assert e.review_state == "auto" and svc.tracker.get(job).status == "rejected"
    undone = svc.gmail.undo(CLI, e.id)
    assert undone.review_state == "pending" and undone.view == "review"
    assert svc.tracker.get(job).status == "applied"
    with pytest.raises(ValidationFailedError):
        svc.gmail.undo(CLI, e.id)
    # sync again: nothing is re-applied behind your back
    svc.gmail.sync(CLI)
    assert svc.tracker.get(job).status == "applied"


def test_never_backwards_never_an_offer(svc: Services, mail: FakeMail) -> None:
    job = tracked_job(svc, "Acme", "Senior Java Engineer", domain="acme-synthetic.com",
                      status="interview")  # fmt: skip
    connect(svc)
    mail.add("r1", mime("Thank you for applying to Acme", "We have received your application."))
    mail.add("r2", mime("Your offer letter", "We are pleased to extend an offer."))
    svc.gmail.sync(CLI)
    by_subject = {e.subject: e for e in svc.gmail.messages()}
    ack = by_subject["Thank you for applying to Acme"]
    assert ack.review_state == "pending"  # applied after interview would go backwards
    offer = by_subject["Your offer letter"]
    assert offer.review_state == "pending" and offer.view == "review"
    assert svc.tracker.get(job).status == "interview"


def test_an_untracked_job_is_tracked_from_its_acknowledgement(
    svc: Services, mail: FakeMail
) -> None:
    result = svc.intake.from_text(
        CLI, title="Platform Engineer", company="Initech", location="Remote",
        text="Remote role open to India.", url="https://careers.example/initech/platform",
    )  # fmt: skip
    job = str(result.job_id)
    connect(svc)
    mail.add("r1", mime("Thank you for applying for the Platform Engineer role at Initech",
                        "We have received your application.",
                        sender="Initech <no-reply@greenhouse.io>"))  # fmt: skip
    svc.gmail.sync(CLI)
    (e,) = svc.gmail.messages()
    assert e.job_id == job and e.review_state == "auto"
    assert e.match_reason and "not tracked yet" in e.match_reason
    assert svc.tracker.get(job).status == "applied"


def test_new_kinds_views_and_your_corrections(svc: Services, mail: FakeMail) -> None:
    connect(svc)
    mail.add("r1", mime("Quick question", "Could you please share your current CTC and notice "
                        "period?", sender="Riya <riya@initech-synthetic.com>"))  # fmt: skip
    mail.add("r2", mime("Position update", "The position has been put on hold for now.",
                        sender="Globex Careers <careers@globex-synthetic.com>"))  # fmt: skip
    promo = MimeMessage()
    promo["From"], promo["To"], promo["Subject"] = "News <n@news.example>", "o@x", "Big sale"
    promo["List-Unsubscribe"] = "<mailto:u@news.example>"
    promo.set_content("Upgrade your plan to get interview tips.")
    mail.add("r3", promo.as_bytes())
    svc.gmail.sync(CLI)
    kinds = {e.kind: e for e in svc.gmail.messages()}
    assert set(kinds) == {"info_request", "position_closed"}  # the newsletter isn't shown
    info = kinds["info_request"]
    assert info.view == "action" and [e.id for e in svc.gmail.messages(view="action")] == [info.id]
    closed = kinds["position_closed"]
    assert closed.suggested_status == "closed" and closed.view == "review"  # no job: you decide

    done = svc.gmail.mark_done(CLI, info.id)
    assert done.view == "processed" and svc.gmail.messages(view="action") == []

    fixed = svc.gmail.set_kind(CLI, closed.id, "recruiter")
    assert (fixed.kind, fixed.kind_source, fixed.suggested_status) == ("recruiter", "you", None)
    assert fixed.view == "action"
    with pytest.raises(ValidationFailedError):
        svc.gmail.set_kind(CLI, closed.id, "spam")
    with pytest.raises(ValidationFailedError):
        svc.gmail.messages(view="inbox")


# ------------------------------------------------- several accounts, and drafts (JR-P2-07)


class Mailboxes:
    """Two Google accounts: the one that answers depends on whose sign-in is used."""

    def __init__(self, svc: Services, sessions: sessionmaker[Session]) -> None:
        self.box = {"one@example.com": FakeMail(), "two@example.com": FakeMail()}
        self.scopes = {address: (SCOPE,) for address in self.box}
        self.expired: set[str] = set()
        for address, box in self.box.items():
            box.address = address
        boxes = self

        class OAuth:
            def exchange(self, client: Any, code: str, uri: str, verifier: str) -> Tokens:
                return Tokens(code, 3600, code, boxes.scopes[code])

            def refresh(self, client: Any, token: str) -> Tokens:
                if token in boxes.expired:
                    raise OAuthError("Google refused the request.", code="invalid_grant")
                return Tokens(token, 3600, None, boxes.scopes[token])

            def revoke(self, token: str) -> bool:
                FakeOAuthState.revoked.append(token)
                return True

            def close(self) -> None:
                pass

        self.gmail = GmailService(sessions, lambda: KEY, OAuth, lambda t: self.box[t()],
                                  svc.tracker, clock=lambda: NOW)  # fmt: skip

    def connect(self, address: str, *, drafts: bool = False) -> int:
        if drafts:
            self.scopes[address] = (SCOPE, DRAFT_SCOPE)
        view = self.gmail.connect(CLI, CLIENT, address, "http://127.0.0.1:1/", "v", drafts=drafts)
        assert view.email == address and view.id is not None
        return view.id


@pytest.fixture
def boxes(svc: Services, sessions: sessionmaker[Session], mail: FakeMail) -> Mailboxes:
    return Mailboxes(svc, sessions)


def test_two_accounts_sync_and_reconnect_on_their_own(boxes: Mailboxes) -> None:
    gmail = boxes.gmail
    assert (boxes.connect("one@example.com"), boxes.connect("two@example.com")) == (1, 2)
    assert boxes.connect("one@example.com") == 1  # a new sign-in, not a new account
    gmail.set_filters(CLI, account_id=2, senders=["jobs@two.example"])
    # The same Gmail id in two mailboxes is two messages.
    boxes.box["one@example.com"].add("m1", mime("Interview invitation", "x"))
    boxes.box["two@example.com"].add("m1", mime("Interview invitation at Beta", "x"))
    r = gmail.sync(CLI)
    assert (r.listed, r.stored, r.failed) == (2, 2, [])
    assert gmail.sync(CLI).skipped_known == 2
    assert "jobs@two.example" in boxes.box["two@example.com"].queries[0]
    assert "jobs@two.example" not in boxes.box["one@example.com"].queries[0]
    assert len(gmail.messages()) == 2


def test_one_failing_account_does_not_stop_the_other(boxes: Mailboxes) -> None:
    gmail = boxes.gmail
    boxes.connect("one@example.com")
    boxes.connect("two@example.com")
    boxes.box["two@example.com"].add("m1", mime("Interview invitation", "x"))
    boxes.expired.add("one@example.com")
    r = gmail.sync(CLI)
    assert r.stored == 1 and r.expired == ["one@example.com"] and len(r.failed) == 1
    assert [a.status for a in gmail.accounts()] == ["invalid_grant", "connected"]
    r = gmail.sync(CLI)  # the expired one is left alone until it is connected again
    assert r.failed == [] and r.expired == [] and gmail.is_connected()
    assert gmail.reclassify(CLI).checked == 1  # the working mailbox alone
    boxes.box["two@example.com"].fail = GmailError(503, "down")
    with pytest.raises(GmailSetupError, match="503"):
        gmail.sync(CLI)
    gmail.disconnect(CLI, account_id=2)
    assert FakeOAuthState.revoked == ["two@example.com"]
    assert not gmail.is_connected() and gmail.accounts()[0].fingerprint
    with pytest.raises(NotFoundError):
        gmail.disconnect(CLI, account_id=9)


def test_at_most_five_accounts(boxes: Mailboxes) -> None:
    for i in range(6):
        address = f"box{i}@example.com"
        boxes.box[address], boxes.scopes[address] = FakeMail(), (SCOPE,)
        boxes.box[address].address = address
        if i < 5:
            boxes.connect(address)
    with pytest.raises(GmailSetupError, match="At most 5"):
        boxes.connect("box5@example.com")


def test_drafts_only_where_allowed(boxes: Mailboxes) -> None:
    gmail = boxes.gmail
    boxes.connect("one@example.com")
    with pytest.raises(GmailSetupError, match="--drafts"):
        gmail.save_draft(CLI, b"x")
    # Asked for drafts, and the owner unticked it: reading works, drafts don't.
    view = gmail.connect(CLI, CLIENT, "one@example.com", "http://127.0.0.1:1/", "v", drafts=True)
    assert view.status == "connected" and not view.can_draft
    boxes.connect("two@example.com", drafts=True)
    first = gmail.save_draft(CLI, b"first")
    assert (first.email, first.account_id) == ("two@example.com", 2)
    drafts = boxes.box["two@example.com"].drafts
    again = gmail.save_draft(CLI, b"second", replace=(2, first.id))
    assert again.id == first.id and list(drafts.values()) == [b"second"]
    drafts.clear()  # sent or deleted in Gmail: a new one is made
    assert gmail.save_draft(CLI, b"third", replace=(2, first.id)).id in drafts
    boxes.box["two@example.com"].fail = GmailError(500, "down")
    with pytest.raises(GmailSetupError, match="did not save"):
        gmail.save_draft(CLI, b"x")
