"""Gmail integration (Phase 6): read-only sync of job-related email.

The owner connects their own Gmail accounts with an OAuth client from their own Google
Cloud project. JobRadar asks for ``gmail.readonly``, and for ``gmail.compose`` only when
the owner wants application emails saved as drafts. It has no code that sends mail. Each
account syncs on its own: one that fails never stops the others. The client secret and refresh token
are stored AES-256-GCM encrypted and are never returned or logged.

A sync lists recent messages that look job-related, parses each one locally, and keeps
only what the owner needs: sender, subject, a label with its evidence, a redacted excerpt
(purged after 30 days) and the leads found in alert emails. Unrelated messages leave only
their Gmail id behind, so they are not downloaded again. Nothing ever changes in the
mailbox, and no tracker status changes without the owner's confirmation.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.company_registry import find_company
from jobradar.application.errors import AppError, NotFoundError, ValidationFailedError
from jobradar.application.refs import resolve, short
from jobradar.application.tracker import TrackerService
from jobradar.domain.companies import name_similarity, registrable_domain
from jobradar.domain.email import (
    ACTION_KINDS,
    ALERT_SENDERS,
    ATS_SENDERS,
    MAX_RAW_BYTES,
    SUGGESTED_STATUS,
    UNSTORED,
    EmailKind,
    EmailParseError,
    alert_leads,
    classify,
    excerpt,
    parse_rfc822,
    platform_for,
    route,
)
from jobradar.domain.text import normalize_title
from jobradar.domain.tracker import ACTIVE, AppStatus
from jobradar.infrastructure.crypto import DataKey, DataKeyError, Sealed
from jobradar.infrastructure.db.models import (
    Application,
    Company,
    CompanyDomain,
    EmailMessage,
    GmailAccount,
    Job,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.gmail.client import GmailError, MessageRef, RawMessage
from jobradar.infrastructure.gmail.oauth import DRAFT_SCOPE, SCOPE, OAuthClient, OAuthError, Tokens

_AAD_TOKEN = "gmail_refresh_token"  # noqa: S105 (an AEAD context label, not a secret)
_AAD_CLIENT = "gmail_oauth_client"
SETUP_ACTORS = (ActorKind.CLI, ActorKind.WEB)
EXCERPT_TTL = timedelta(days=30)
MAX_SYNC = 500
CATCH_UP_AFTER = timedelta(days=2)
MAX_SENDERS = 50
MAX_ACCOUNTS = 5
_LIVE = ("connected", "unreachable")  # a sync can be tried
DEFAULT_LOOKBACK_DAYS = 30
_KEYWORDS = (
    '"thank you for applying" OR "your application" OR "application received" OR '
    'interview OR assessment OR "offer letter" OR "job alert" OR "jobs for you" OR '
    '"not moving forward" OR "other candidates" OR "next steps" OR "notice period" OR '
    '"no longer open" OR "on hold"'
)
_TRACKED = frozenset(s.value for s in ACTIVE) | {AppStatus.SHORTLISTED.value, "new"}


class GmailSetupError(AppError):
    code = "gmail_setup_failed"


class OAuthPort(Protocol):
    def exchange(
        self, client: OAuthClient, code: str, redirect_uri: str, verifier: str
    ) -> Tokens: ...
    def refresh(self, client: OAuthClient, refresh_token: str) -> Tokens: ...
    def revoke(self, token: str) -> bool: ...
    def close(self) -> None: ...


class MailPort(Protocol):
    def profile(self) -> dict[str, Any]: ...
    def list_messages(
        self, query: str, *, label_ids: list[str] | None = ..., max_results: int = ...,
        page_token: str | None = ...,
    ) -> tuple[list[MessageRef], str | None]: ...  # fmt: skip
    def get_raw(self, message_id: str) -> RawMessage: ...
    def labels(self) -> list[dict[str, Any]]: ...
    def save_draft(self, raw: bytes, draft_id: str | None = ...) -> str: ...
    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class GmailStatus:
    status: str
    email: str | None
    fingerprint: str | None
    connected_at: datetime | None
    last_sync_at: datetime | None
    last_sync_count: int | None
    last_error: str | None
    filters: dict[str, Any]
    pending_review: int
    id: int | None = None
    can_draft: bool = False  # the owner allowed saving drafts in this mailbox


@dataclass(frozen=True, slots=True)
class SavedDraft:
    id: str
    account_id: int
    email: str


@dataclass(frozen=True, slots=True)
class ReclassifyResult:
    checked: int
    changed: int
    withdrawn: int  # pending suggestions that no longer hold
    became_other: int
    leads: int


@dataclass(frozen=True, slots=True)
class SyncResult:
    listed: int
    downloaded: int
    stored: int
    skipped_known: int
    unreadable: int
    by_kind: dict[str, int] = field(default_factory=dict)
    to_review: int = 0
    purged_excerpts: int = 0
    failed: list[str] = field(default_factory=list)  # accounts that could not be read, and why
    expired: list[str] = field(default_factory=list)  # accounts whose sign-in ended just now


@dataclass(frozen=True, slots=True)
class EmailView:
    id: str
    received_at: datetime
    sender: str
    sender_domain: str
    subject: str
    kind: str
    confidence: str
    evidence: list[str]
    platform: str | None
    company_hint: str | None
    company_id: str | None
    company_name: str | None
    job_id: str | None
    job_title: str | None
    match_reason: str | None
    suggested_status: str | None
    review_state: str
    leads: list[dict[str, Any]]
    excerpt: str | None
    # JR-P1-02: routing
    needs_action: bool = False
    action_done_at: datetime | None = None
    auto_status: str | None = None
    previous_status: str | None = None
    kind_source: str = "rules"
    # ``action`` (you have to do something), ``review`` (a status change to confirm) or
    # ``processed`` (handled, or kept for the record)
    view: str = "processed"


class GmailService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_key: Callable[[], DataKey],
        oauth_factory: Callable[[], OAuthPort],
        mail_factory: Callable[[Callable[[], str]], MailPort],
        tracker: TrackerService,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._data_key = data_key
        self._oauth_factory = oauth_factory
        self._mail_factory = mail_factory
        self._tracker = tracker
        self._now = clock

    # ------------------------------------------------------------- connection

    def connect(
        self, actor: Actor, client: OAuthClient, code: str, redirect_uri: str, verifier: str,
        *, drafts: bool = False,
    ) -> GmailStatus:  # fmt: skip
        """Finish the owner's consent: exchange the code, check the scope, store encrypted.

        An address that is already here is reconnected; a new one is added. ``drafts``
        says the owner was asked for drafts too. They may refuse: reading still works."""
        _require_setup_actor(actor)
        try:
            key = self._data_key()
        except DataKeyError as exc:
            raise GmailSetupError(str(exc)) from exc
        oauth = self._oauth_factory()
        try:
            tokens = oauth.exchange(client, code, redirect_uri, verifier)
            if not tokens.refresh_token:
                raise GmailSetupError("Google did not return a refresh token. Try again.")
            if SCOPE not in tokens.scopes:
                oauth.revoke(tokens.refresh_token)
                raise GmailSetupError("Read-only Gmail access was not granted. Try again.")
            allowed = {SCOPE, DRAFT_SCOPE} if drafts else {SCOPE}
            extra = [s for s in tokens.scopes if s not in allowed and "mail" in s]
            if extra:  # never keep more mailbox access than was asked for
                oauth.revoke(tokens.refresh_token)
                raise GmailSetupError("Google granted more access than asked for; refused.")
            mail = self._mail_factory(lambda: tokens.access_token)
            try:
                address = str(mail.profile().get("emailAddress") or "")[:320].lower()
            finally:
                mail.close()
        except OAuthError as exc:
            self._audit(actor, "gmail.connect_failed", outcome=exc.code)
            raise GmailSetupError(str(exc)) from None
        except GmailError as exc:
            self._audit(actor, "gmail.connect_failed", outcome=f"gmail_{exc.status}")
            raise GmailSetupError("Connected, but Gmail could not be read. Is the Gmail API "
                                  "enabled in your Google Cloud project?") from None  # fmt: skip
        finally:
            oauth.close()
        sealed_client = key.seal(client.to_json(), _AAD_CLIENT)
        sealed_token = key.seal(tokens.refresh_token, _AAD_TOKEN)
        now = self._now()
        with transaction(self._sessions) as session:
            rows = session.scalars(
                select(GmailAccount).order_by(GmailAccount.id).with_for_update()
            ).all()
            row = next((r for r in rows if (r.email or "").lower() == address), None) or next(
                (r for r in rows if r.email is None),
                None,  # filters chosen before connecting
            )
            if row is None:
                if len(rows) >= MAX_ACCOUNTS:
                    raise GmailSetupError(f"At most {MAX_ACCOUNTS} Gmail accounts.")
                row = GmailAccount(id=max((r.id for r in rows), default=0) + 1,
                                   filters=_default_filters())  # fmt: skip
                session.add(row)
            row.email = address
            row.client_ciphertext, row.client_nonce = sealed_client.ciphertext, sealed_client.nonce
            row.token_ciphertext, row.token_nonce = sealed_token.ciphertext, sealed_token.nonce
            row.key_id = sealed_token.key_id
            row.fingerprint = key.fingerprint(tokens.refresh_token)
            row.scopes = " ".join(tokens.scopes)[:300]
            row.status, row.last_error = "connected", None
            row.connected_at = row.updated_at = now
            account_id = row.id
            audit.record(session, actor, "gmail.connected", "gmail_account", str(account_id),
                         fingerprint=row.fingerprint,
                         drafts=DRAFT_SCOPE in tokens.scopes)  # fmt: skip
        return self.status(account_id)

    def disconnect(
        self, actor: Actor, *, account_id: int | None = None, revoke: bool = True
    ) -> GmailStatus:
        _require_setup_actor(actor)
        account_id = self._account(account_id).id or 1
        secrets_ = self._secrets(account_id, optional=True)
        if revoke and secrets_ is not None:
            oauth = self._oauth_factory()
            try:
                oauth.revoke(secrets_[1])
            finally:
                oauth.close()
        with transaction(self._sessions) as session:
            row = session.get(GmailAccount, account_id, with_for_update=True)
            if row is not None:
                row.client_ciphertext = row.client_nonce = None
                row.token_ciphertext = row.token_nonce = None
                row.key_id = row.fingerprint = None
                row.status, row.last_error = "disconnected", None
                row.scopes = None
                row.updated_at = self._now()
                audit.record(session, actor, "gmail.disconnected", "gmail_account",
                             str(account_id))  # fmt: skip
        return self.status(account_id)

    def accounts(self) -> list[GmailStatus]:
        with self._sessions() as session:
            pending = int(
                session.scalar(
                    select(func.count())
                    .select_from(EmailMessage)
                    .where(EmailMessage.review_state == "pending")
                )
                or 0
            )
            return [
                GmailStatus(
                    status=row.status, email=row.email, fingerprint=row.fingerprint,
                    connected_at=row.connected_at, last_sync_at=row.last_sync_at,
                    last_sync_count=row.last_sync_count, last_error=row.last_error,
                    filters={**_default_filters(), **(row.filters or {})},
                    pending_review=pending, id=row.id,
                    can_draft=row.token_ciphertext is not None
                    and DRAFT_SCOPE in (row.scopes or "").split(),
                )
                for row in session.scalars(select(GmailAccount).order_by(GmailAccount.id))
            ]  # fmt: skip

    def status(self, account_id: int | None = None) -> GmailStatus:
        """One account: the given one, else the first that is in use."""
        return self._account(account_id)

    def _account(self, account_id: int | None) -> GmailStatus:
        found = self.accounts()
        if account_id is not None:
            one = next((a for a in found if a.id == account_id), None)
            if one is None:
                raise NotFoundError("Gmail account not found")
            return one
        if not found:
            return GmailStatus("not_configured", None, None, None, None, None, None,
                               _default_filters(), 0)  # fmt: skip
        return next((a for a in found if a.fingerprint), found[0])

    def is_connected(self) -> bool:
        """Whether a sync can be tried. After a lost connection an account is
        "unreachable"; the sign-in is still good, so the next sync tries again."""
        return any(a.status in _LIVE for a in self.accounts())

    def set_filters(
        self,
        actor: Actor,
        *,
        account_id: int | None = None,
        senders: list[str] | None = None,
        label: str | None = None,
        clear_label: bool = False,
        lookback_days: int | None = None,
    ) -> GmailStatus:
        """Extra senders to include, an optional Gmail label to limit the sync to, and how
        far back the first sync looks."""
        if actor.kind not in SETUP_ACTORS:
            raise ValidationFailedError("Gmail settings can be changed only on the computer.")
        account_id = self._account(account_id).id or 1
        with transaction(self._sessions) as session:
            row = session.get(GmailAccount, account_id, with_for_update=True)
            if row is None:
                row = GmailAccount(id=account_id, filters=_default_filters())
                session.add(row)
            filters = {**_default_filters(), **(row.filters or {})}
            if senders is not None:
                filters["senders"] = _clean_senders(senders)
            if clear_label:
                filters["label"] = None
            elif label is not None:
                filters["label"] = _clean_label(label)
            if lookback_days is not None:
                if not 1 <= lookback_days <= 365:
                    raise ValidationFailedError("Look-back must be 1 to 365 days.")
                filters["lookback_days"] = lookback_days
            row.filters = filters
            row.updated_at = self._now()
            audit.record(session, actor, "gmail.filters_changed", "gmail_account",
                         str(account_id), senders=len(filters["senders"]),
                         label=bool(filters["label"]))  # fmt: skip
        return self.status(account_id)

    # ------------------------------------------------------------------- sync

    def sync(
        self, actor: Actor, *, max_messages: int = 200, account_id: int | None = None
    ) -> SyncResult:
        """Download and classify new job-related messages in every account (or one).

        An account that fails is reported in ``failed`` and never stops the others; only
        when none could be read is it an error."""
        if account_id is not None:
            targets = [self._account(account_id)]
        else:
            signed_in = [a for a in self.accounts() if a.fingerprint]
            targets = [a for a in signed_in if a.status in _LIVE] or signed_in
        if not targets:
            raise GmailSetupError("Gmail is not connected. Run 'jobradar gmail connect'.")
        total: SyncResult | None = None
        failed: list[str] = []
        expired: list[str] = []
        problem: AppError | None = None
        for account in targets:
            try:
                one = self._sync_account(actor, account, max_messages)
            except AppError as exc:
                problem = problem or exc
                failed.append(f"{account.email or 'Gmail'}: {exc}")
                if self.status(account.id).status == "invalid_grant":
                    expired.append(account.email or "Gmail")
                continue
            total = one if total is None else _add(total, one)
        if total is None:
            raise problem or GmailSetupError("Gmail could not be read.")
        return dataclasses.replace(
            total, failed=failed, expired=expired, purged_excerpts=self.purge_excerpts()
        )

    def _sync_account(self, actor: Actor, status: GmailStatus, max_messages: int) -> SyncResult:
        account_id = status.id or 1
        max_messages = max(1, min(max_messages, MAX_SYNC))
        mail = self._open_mail(account_id)
        started = self._now()
        if status.last_sync_at is not None and started - status.last_sync_at > CATCH_UP_AFTER:
            max_messages = MAX_SYNC  # after a gap, read further so older mail is not lost
        query = build_query(status.filters, since=self._since(status))
        try:
            label_ids = self._label_ids(mail, status.filters.get("label"))
            refs = list(self._list(mail, query, label_ids, max_messages))
            result = self._ingest(actor, mail, refs, account_id)
        except GmailError as exc:
            transient = exc.status in (0, 429) or exc.status >= 500
            state = "unreachable" if transient else "connected"
            self._set_state(account_id, state, f"Gmail error {exc.status}: {exc.message}")
            raise GmailSetupError(f"Gmail sync failed ({exc.status}).") from None
        finally:
            mail.close()
        with transaction(self._sessions) as session:
            row = session.get(GmailAccount, account_id, with_for_update=True)
            if row is not None:
                row.status, row.last_error = "connected", None
                row.last_sync_at = started
                row.last_sync_count = result.stored
            audit.record(session, actor, "gmail.synced", "gmail_account", str(account_id),
                         listed=result.listed, stored=result.stored)  # fmt: skip
        return result

    def _open_mail(self, account_id: int) -> MailPort:
        client, refresh_token = self._secrets(account_id)
        oauth = self._oauth_factory()
        try:
            tokens = oauth.refresh(client, refresh_token)
        except OAuthError as exc:
            self._set_state(account_id,
                            "invalid_grant" if exc.code in ("invalid_grant", "invalid_client")
                            else "unreachable", str(exc))  # fmt: skip
            raise GmailSetupError(str(exc)) from None
        finally:
            oauth.close()
        return self._mail_factory(lambda: tokens.access_token)

    # ----------------------------------------------------------------- drafts

    def save_draft(
        self, actor: Actor, raw: bytes, *, account_id: int | None = None,
        replace: tuple[int, str] | None = None,
    ) -> SavedDraft:  # fmt: skip
        """Put a finished message in the Drafts folder of an account that allows it.

        ``replace`` names an earlier draft (account, id) to overwrite; when it is gone or
        in another mailbox, a new draft is made. Nothing is sent: the owner does that."""
        able = [a for a in self.accounts() if a.can_draft and a.status in _LIVE]
        if account_id is not None:
            able = [a for a in able if a.id == account_id]
        if not able:
            raise GmailSetupError(
                "No connected Gmail account lets JobRadar save drafts. Copy the email "
                "instead, or run 'jobradar gmail connect --drafts'."
            )
        account = next((a for a in able if replace and a.id == replace[0]), able[0])
        account_id = account.id or 0
        mail = self._open_mail(account_id)
        old = replace[1] if replace and replace[0] == account_id else None
        try:
            try:
                draft_id = mail.save_draft(raw, old)
            except GmailError as exc:
                if old is None or exc.status not in (400, 404):
                    raise
                draft_id = mail.save_draft(raw)  # the owner sent or deleted the old one
        except GmailError as exc:
            raise GmailSetupError(f"Gmail did not save the draft ({exc.status}).") from None
        finally:
            mail.close()
        with transaction(self._sessions) as session:
            audit.record(session, actor, "gmail.draft_saved", "gmail_account", str(account_id),
                         size=len(raw))  # fmt: skip
        return SavedDraft(draft_id, account_id, account.email or "")

    def reclassify(self, actor: Actor) -> ReclassifyResult:
        """Label stored job emails again with the current rules (after a rules update).

        Messages are downloaded again by id (bodies are never kept). Emails the owner has
        already accepted or dismissed keep their decision; a pending suggestion that no
        longer holds is withdrawn, and mail that turns out to be unrelated keeps only its id.
        """
        with self._sessions() as session:
            rows = session.execute(
                select(EmailMessage.id, EmailMessage.provider_id, EmailMessage.kind,
                       EmailMessage.account_id)
                .where(EmailMessage.kind.not_in([k.value for k in UNSTORED]),
                       EmailMessage.review_state.in_(("pending", "none")),
                       EmailMessage.kind_source == "rules")
            ).all()  # fmt: skip
        changed = withdrawn = became_other = leads_found = 0
        mails: dict[int, MailPort] = {}
        problem: AppError | None = None
        checked = []
        try:
            for account in self.accounts():
                if account.id is None or not account.fingerprint:
                    continue
                try:
                    mails[account.id] = self._open_mail(account.id)
                except AppError as exc:  # the other mailboxes can still be checked
                    problem = problem or exc
            if not mails:
                raise problem or GmailSetupError(
                    "Gmail is not connected. Run 'jobradar gmail connect'."
                )
            for row_id, provider_id, old_kind, account_id in rows:
                mail = mails.get(account_id or 0)
                if mail is None:
                    continue
                checked.append(row_id)
                try:
                    raw = mail.get_raw(provider_id)
                    parsed = parse_rfc822(raw.raw)
                except (GmailError, EmailParseError):
                    continue
                label = classify(parsed)
                leads = [dataclasses.asdict(lead) for lead in alert_leads(parsed)] if (
                    label.kind == EmailKind.JOB_ALERT) else []  # fmt: skip
                leads_found += len(leads)
                with transaction(self._sessions) as session:
                    msg = session.get(EmailMessage, row_id, with_for_update=True)
                    if msg is None or msg.review_state not in ("pending", "none"):
                        continue
                    if label.kind in UNSTORED:
                        msg.kind, msg.confidence = label.kind.value, "low"
                        msg.evidence, msg.leads, msg.needs_action = [], [], False
                        msg.sender_address = msg.sender_name = msg.sender_domain = ""
                        msg.subject, msg.excerpt, msg.suggested_status = "", None, None
                        msg.platform = msg.company_hint = msg.role_hint = None
                        withdrawn += msg.review_state == "pending"
                        msg.review_state = "none"
                        became_other += 1
                        changed += 1
                        continue
                    suggested = label.suggested_status
                    if msg.review_state == "pending" and suggested != msg.suggested_status:
                        withdrawn += 1
                        msg.review_state = "pending" if suggested else "none"
                    changed += old_kind != label.kind.value
                    msg.kind, msg.confidence = label.kind.value, label.confidence
                    msg.evidence, msg.platform = label.evidence[:5], label.platform
                    msg.company_hint, msg.role_hint = label.company_hint, label.role_hint
                    msg.suggested_status, msg.leads = suggested, leads
                    if _third_party_sender(parsed.sender_domain):
                        msg.sender_name = ""
        finally:
            for opened in mails.values():
                opened.close()
        for row_id in checked:
            self._settle(actor, row_id, rematch=True)
        with transaction(self._sessions) as session:
            audit.record(session, actor, "gmail.reclassified", "gmail_account", "all",
                         checked=len(checked), changed=changed)  # fmt: skip
        return ReclassifyResult(len(checked), changed, withdrawn, became_other, leads_found)

    def _since(self, status: GmailStatus) -> datetime:
        if status.last_sync_at is not None:
            return status.last_sync_at - timedelta(days=1)  # overlap; known ids are skipped
        days = int(status.filters.get("lookback_days") or DEFAULT_LOOKBACK_DAYS)
        return self._now() - timedelta(days=days)

    def _label_ids(self, mail: MailPort, label: str | None) -> list[str] | None:
        if not label:
            return None
        for item in mail.labels():
            if str(item.get("name") or "").casefold() == label.casefold():
                return [str(item["id"])]
        raise ValidationFailedError(f'No Gmail label named "{label}".')

    def _list(
        self, mail: MailPort, query: str, label_ids: list[str] | None, limit: int
    ) -> Iterator[MessageRef]:
        token: str | None = None
        seen = 0
        while seen < limit:
            refs, token = mail.list_messages(
                query, label_ids=label_ids, max_results=min(100, limit - seen), page_token=token
            )
            for ref in refs[: limit - seen]:
                seen += 1
                yield ref
            if not token or not refs:
                return

    def _ingest(
        self, actor: Actor, mail: MailPort, refs: list[MessageRef], account_id: int
    ) -> SyncResult:
        known: set[str] = set()
        if refs:
            with self._sessions() as session:
                known = set(
                    session.scalars(
                        select(EmailMessage.provider_id).where(
                            EmailMessage.account_id == account_id,
                            EmailMessage.provider_id.in_([r.id for r in refs]),
                        )
                    )
                )
        kinds: Counter[str] = Counter()
        downloaded = stored = unreadable = to_review = 0
        for ref in refs:
            if ref.id in known:
                continue
            raw = mail.get_raw(ref.id)
            downloaded += 1
            received = (
                datetime.fromtimestamp(raw.internal_date_ms / 1000, UTC)
                if raw.internal_date_ms
                else self._now()
            )
            try:
                if raw.size > MAX_RAW_BYTES:
                    raise EmailParseError("too large")
                parsed = parse_rfc822(raw.raw)
            except EmailParseError:
                unreadable += 1
                self._store_marker(account_id, raw, received, "other")
                continue
            label = classify(parsed)
            kinds[label.kind.value] += 1
            if label.kind in UNSTORED:
                self._store_marker(account_id, raw, received, label.kind.value)
                continue
            leads = [dataclasses.asdict(lead) for lead in alert_leads(parsed)] if (
                label.kind == EmailKind.JOB_ALERT
            ) else []  # fmt: skip
            with transaction(self._sessions) as session:
                company_id, job_id, reason = _match(
                    session, account_id, raw.thread_id, parsed.sender_domain,
                    label.company_hint, label.role_hint,
                )  # fmt: skip
                suggested = label.suggested_status
                review = "pending" if suggested else "none"
                if review == "pending" and job_id is not None:
                    app = session.scalar(
                        select(Application).where(
                            Application.job_id == job_id, mine(session, Application.user_id)
                        )
                    )
                    if app is not None and app.status == suggested:
                        review = "none"  # the tracker already says this
                inserted = session.execute(
                    pg_insert(EmailMessage)
                    .values(
                        id=uuid.uuid4(), user_id=scoped_user_id(session),
                        account_id=account_id, provider_id=raw.id, thread_id=raw.thread_id,
                        received_at=received, sender_address=parsed.sender_address,
                        sender_name="" if _third_party_sender(parsed.sender_domain)
                        else parsed.sender_name,
                        sender_domain=parsed.sender_domain[:253],
                        subject=parsed.subject, kind=label.kind.value,
                        confidence=label.confidence, evidence=label.evidence[:5],
                        platform=label.platform, company_hint=label.company_hint,
                        role_hint=label.role_hint, company_id=company_id, job_id=job_id,
                        match_reason=reason, suggested_status=suggested, review_state=review,
                        leads=leads, excerpt=excerpt(parsed.text),
                    )
                    .on_conflict_do_nothing(index_elements=["account_id", "provider_id"])
                    .returning(EmailMessage.id)
                ).scalar()  # fmt: skip
            if inserted is not None:
                stored += 1
                to_review += self._settle(actor, inserted) == "pending"
        return SyncResult(
            listed=len(refs), downloaded=downloaded, stored=stored,
            skipped_known=len(known), unreadable=unreadable, by_kind=dict(kinds),
            to_review=to_review,
        )  # fmt: skip

    def _store_marker(
        self, account_id: int, raw: RawMessage, received: datetime, kind: str
    ) -> None:
        """Remember an unrelated message by id only, so it is not downloaded again."""
        with transaction(self._sessions) as session:
            session.execute(
                pg_insert(EmailMessage)
                .values(
                    id=uuid.uuid4(), user_id=scoped_user_id(session),
                    account_id=account_id, provider_id=raw.id, thread_id=raw.thread_id,
                    received_at=received, kind=kind, confidence="low", evidence=[],
                    review_state="none", leads=[], sender_address="", sender_name="",
                    sender_domain="", subject="",
                )
                .on_conflict_do_nothing(index_elements=["account_id", "provider_id"])
            )  # fmt: skip

    def purge_excerpts(self) -> int:
        cutoff = self._now() - EXCERPT_TTL
        with transaction(self._sessions) as session:
            ids = session.scalars(
                update(EmailMessage)
                .where(EmailMessage.received_at < cutoff, EmailMessage.excerpt.is_not(None))
                .values(excerpt=None, excerpt_purged_at=self._now())
                .returning(EmailMessage.id)
            ).all()
        return len(ids)

    # ----------------------------------------------------------------- review

    def messages(
        self,
        *,
        kind: str | None = None,
        review: str | None = None,
        job_id: str | None = None,
        limit: int = 50,
        view: str | None = None,
    ) -> list[EmailView]:
        limit = max(1, min(limit, 500))
        if kind is not None and kind not in {k.value for k in EmailKind}:
            raise ValidationFailedError("unknown email kind")
        if view is not None and view not in ("action", "review", "processed"):
            raise ValidationFailedError("view must be action, review or processed")
        with self._sessions() as session:
            stmt = select(EmailMessage).where(EmailMessage.kind.not_in([k.value for k in UNSTORED]))
            open_action = and_(EmailMessage.needs_action.is_(True),
                               EmailMessage.action_done_at.is_(None))  # fmt: skip
            if view == "review":
                stmt = stmt.where(EmailMessage.review_state == "pending")
            elif view == "action":
                stmt = stmt.where(EmailMessage.review_state != "pending", open_action)
            elif view == "processed":
                stmt = stmt.where(EmailMessage.review_state != "pending", ~open_action)
            if kind:
                stmt = stmt.where(EmailMessage.kind == kind)
            if review:
                stmt = stmt.where(EmailMessage.review_state == review)
            if job_id:
                stmt = stmt.where(EmailMessage.job_id == self._ref(Job, job_id, "job"))
            rows = session.scalars(stmt.order_by(EmailMessage.received_at.desc()).limit(limit))
            return [_view(session, row) for row in rows]

    def get(self, ref: str) -> EmailView:
        email_id = self._ref(EmailMessage, ref, "email")
        with self._sessions() as session:
            row = session.get(EmailMessage, email_id)
            if row is None:
                raise NotFoundError("email not found")
            return _view(session, row)

    def accept(
        self, actor: Actor, ref: str, *, job_ref: str | None = None, status: str | None = None
    ) -> EmailView:
        """Apply the suggested tracker status (or ``status``) to the matched (or given) job."""
        email_id = self._ref(EmailMessage, ref, "email")
        with self._sessions() as session:
            row = session.get(EmailMessage, email_id)
            if row is None:
                raise NotFoundError("email not found")
            job_uuid = self._ref(Job, job_ref, "job") if job_ref else row.job_id
            new_status = status or row.suggested_status
        if job_uuid is None:
            raise ValidationFailedError(
                "This email is not matched to a job yet. Give the job to apply it to."
            )
        if not new_status:
            raise ValidationFailedError("This email suggests no status. Give one.")
        self._tracker.set_status(
            actor, str(job_uuid), new_status,
            note=f"From email {short(str(email_id))}",
            idempotency_key=f"email:{email_id}:{new_status}",
        )  # fmt: skip
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, email_id, with_for_update=True)
            if row is not None:
                row.job_id = job_uuid
                row.review_state = "accepted"
                row.reviewed_at = self._now()
                if job_ref:
                    row.match_reason = "chosen by owner"
                audit.record(session, actor, "email.accepted", "email_message", str(email_id),
                             status=new_status)  # fmt: skip
        return self.get(str(email_id))

    def dismiss(self, actor: Actor, ref: str) -> EmailView:
        target = self._ref(EmailMessage, ref, "email")
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, target, with_for_update=True)
            if row is None:
                raise NotFoundError("email not found")
            row.review_state = "dismissed"
            row.reviewed_at = self._now()
            audit.record(session, actor, "email.dismissed", "email_message", str(row.id))
            email_id = str(row.id)
        return self.get(email_id)

    # --------------------------------------------------------------- helpers

    # --------------------------------------------------------- routing (JR-P1-02)

    def _settle(self, actor: Actor, email_id: uuid.UUID, *, rematch: bool = False) -> str:
        """Route one email: set the tracker status when it is safe to (see
        ``domain.email.route``), otherwise leave it for review; flag what needs action.
        Returns the review state. Decisions you made are never touched."""
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, email_id, with_for_update=True)
            if row is None or row.review_state not in ("pending", "none"):
                return row.review_state if row is not None else "none"
            if row.kind in {k.value for k in UNSTORED}:
                return row.review_state
            if rematch and row.job_id is None:
                company_id, job_id, reason = _match(
                    session,
                    row.account_id,
                    row.thread_id,
                    row.sender_domain,
                    row.company_hint,
                    row.role_hint,
                )
                row.company_id = row.company_id or company_id
                row.job_id, row.match_reason = job_id, reason or row.match_reason
            current = _status_of(session, row.job_id)
            plan = route(EmailKind(row.kind), row.confidence,
                         job_matched=row.job_id is not None, current=current)  # fmt: skip
            row.needs_action = plan.needs_action
            if plan.apply_status is None:
                row.review_state = "pending" if plan.needs_review else "none"
                return row.review_state
            if row.job_id is None:  # route() applies a status only to a matched job
                return row.review_state
            job_id, status = row.job_id, plan.apply_status
        self._tracker.set_status(
            actor, str(job_id), status, note=f"From email {short(str(email_id))} (automatic)",
            idempotency_key=f"email:{email_id}:{status}",
        )  # fmt: skip
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, email_id, with_for_update=True)
            if row is not None:
                row.review_state, row.auto_status = "auto", status
                row.previous_status, row.reviewed_at = current, self._now()
                audit.record(session, actor, "email.auto_applied", "email_message",
                             str(email_id), status=status, previous=current)  # fmt: skip
        return "auto"

    def undo(self, actor: Actor, ref: str) -> EmailView:
        """Put the tracker back the way it was before an automatic update; the email then
        waits for your decision."""
        email_id = self._ref(EmailMessage, ref, "email")
        with self._sessions() as session:
            row = session.get(EmailMessage, email_id)
            if row is None:
                raise NotFoundError("email not found")
            if row.review_state != "auto" or row.job_id is None or row.auto_status is None:
                raise ValidationFailedError("Only an automatic update can be undone.")
            job_id, applied, previous = row.job_id, row.auto_status, row.previous_status
            now_status = _status_of(session, job_id)
        if now_status == applied:  # changed since? then leave the tracker alone
            self._tracker.set_status(
                actor, str(job_id), previous or "new",
                note=f"Undid the automatic update from email {short(str(email_id))}",
                idempotency_key=f"email:{email_id}:undo:{applied}:{uuid.uuid4().hex[:8]}",
            )  # fmt: skip
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, email_id, with_for_update=True)
            if row is not None:
                row.review_state, row.auto_status, row.previous_status = "pending", None, None
                row.reviewed_at = self._now()
                audit.record(session, actor, "email.auto_undone", "email_message",
                             str(email_id), status=applied, restored=previous)  # fmt: skip
        return self.get(str(email_id))

    def set_kind(self, actor: Actor, ref: str, kind: str) -> EmailView:
        """Your correction of the category. It sticks through re-labelling; a status it
        implies waits for you to accept it."""
        try:
            new = EmailKind(kind)
        except ValueError as exc:
            raise ValidationFailedError("unknown email kind") from exc
        email_id = self._ref(EmailMessage, ref, "email")
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, email_id, with_for_update=True)
            if row is None:
                raise NotFoundError("email not found")
            if row.review_state == "auto":
                raise ValidationFailedError("Undo the automatic update first.")
            before = row.kind
            row.kind, row.kind_source = new.value, "you"
            row.suggested_status = SUGGESTED_STATUS.get(new)
            row.needs_action = new in ACTION_KINDS and row.action_done_at is None
            if row.review_state in ("pending", "none"):
                row.review_state = "pending" if row.suggested_status else "none"
            audit.record(session, actor, "email.kind_changed", "email_message", str(email_id),
                         previous=before, kind=new.value)  # fmt: skip
        return self.get(str(email_id))

    def mark_done(self, actor: Actor, ref: str, *, done: bool = True) -> EmailView:
        email_id = self._ref(EmailMessage, ref, "email")
        with transaction(self._sessions) as session:
            row = session.get(EmailMessage, email_id, with_for_update=True)
            if row is None:
                raise NotFoundError("email not found")
            row.action_done_at = self._now() if done else None
            audit.record(session, actor, "email.action_done" if done else "email.action_reopened",
                         "email_message", str(email_id))  # fmt: skip
        return self.get(str(email_id))

    def _ref(self, model: Any, ref: str, what: str) -> uuid.UUID:
        return uuid.UUID(resolve(self._sessions, model, ref, what))

    def stored_client(self) -> OAuthClient | None:
        """The OAuth client saved (encrypted) at the last connect, for a reconnect
        after the client file was deleted as the connect message suggests."""
        with self._sessions() as session:
            row = session.scalar(
                select(GmailAccount)
                .where(GmailAccount.client_ciphertext.is_not(None))
                .order_by(GmailAccount.connected_at.desc())
                .limit(1)
            )
            if row is None or row.client_ciphertext is None:
                return None
            sealed = Sealed(row.client_ciphertext, row.client_nonce or b"", row.key_id or "")
        try:
            return OAuthClient.from_json(self._data_key().open(sealed, _AAD_CLIENT))
        except DataKeyError:
            return None

    def _secrets(self, account_id: int, *, optional: bool = False) -> tuple[OAuthClient, str] | Any:
        with self._sessions() as session:
            row = session.get(GmailAccount, account_id)
            if row is None or row.token_ciphertext is None or row.client_ciphertext is None:
                if optional:
                    return None
                raise GmailSetupError("Gmail is not connected. Run 'jobradar gmail connect'.")
            token = Sealed(row.token_ciphertext, row.token_nonce or b"", row.key_id or "")
            client = Sealed(row.client_ciphertext, row.client_nonce or b"", row.key_id or "")
        try:
            key = self._data_key()
            return OAuthClient.from_json(key.open(client, _AAD_CLIENT)), key.open(token, _AAD_TOKEN)
        except DataKeyError as exc:
            if optional:
                return None
            self._set_state(
                account_id, "invalid_grant", "The data key cannot read the stored sign-in."
            )
            raise GmailSetupError(str(exc)) from exc

    def _set_state(self, account_id: int, status: str, error: str | None) -> None:
        with transaction(self._sessions) as session:
            row = session.get(GmailAccount, account_id, with_for_update=True)
            if row is not None:
                row.status, row.last_error = status, (error or "")[:300] or None
                row.updated_at = self._now()

    def _audit(self, actor: Actor, action: str, **details: Any) -> None:
        with transaction(self._sessions) as session:
            audit.record(session, actor, action, "gmail_account", "new", **details)


# ---------------------------------------------------------------- functions


def _add(a: SyncResult, b: SyncResult) -> SyncResult:
    return SyncResult(
        listed=a.listed + b.listed, downloaded=a.downloaded + b.downloaded,
        stored=a.stored + b.stored, skipped_known=a.skipped_known + b.skipped_known,
        unreadable=a.unreadable + b.unreadable,
        by_kind=dict(Counter(a.by_kind) + Counter(b.by_kind)),
        to_review=a.to_review + b.to_review,
    )  # fmt: skip


def _require_setup_actor(actor: Actor) -> None:
    if actor.kind not in SETUP_ACTORS:
        raise ValidationFailedError("Gmail can be connected only on the computer.")


def _default_filters() -> dict[str, Any]:
    return {"senders": [], "label": None, "lookback_days": DEFAULT_LOOKBACK_DAYS}


def _clean_senders(values: list[str]) -> list[str]:
    out: list[str] = []
    for raw in values:
        value = raw.strip().lower()
        if not value:
            continue
        if not all(c.isalnum() or c in "@.-_+" for c in value) or len(value) > 253:
            raise ValidationFailedError(f"Not an email address or domain: {value[:60]!r}")
        if "." not in value.rpartition("@")[2]:
            raise ValidationFailedError(f"Not an email address or domain: {value[:60]!r}")
        if value not in out:
            out.append(value)
    if len(out) > MAX_SENDERS:
        raise ValidationFailedError(f"At most {MAX_SENDERS} senders.")
    return out


def _clean_label(value: str) -> str:
    value = " ".join(value.split())
    if not 1 <= len(value) <= 100 or any(c in value for c in '"\\{}()'):
        raise ValidationFailedError("A label name is 1-100 characters without quotes.")
    return value


def build_query(filters: dict[str, Any], *, since: datetime) -> str:
    """A Gmail search query for job-related mail since ``since`` (search syntax only)."""
    senders = sorted(set(ALERT_SENDERS) | set(ATS_SENDERS) | set(filters.get("senders") or []))
    from_part = "from:(" + " OR ".join(senders) + ")"
    after = f"after:{int(since.timestamp())}"
    base = f"{after} smaller:5M -in:chats -in:spam -in:trash"
    if filters.get("label"):
        return base  # the label already narrows the sync to what the owner chose
    return f"{base} ({from_part} OR {_KEYWORDS})"


def _match(
    session: Session,
    account_id: int | None,
    thread_id: str,
    sender_domain: str,
    company_hint: str | None,
    role_hint: str | None,
) -> tuple[uuid.UUID | None, uuid.UUID | None, str | None]:
    """Find the company and the tracked job an email is about. Never guesses between jobs."""
    earlier = session.scalar(
        select(EmailMessage)
        .where(
            EmailMessage.account_id == account_id,
            EmailMessage.thread_id == thread_id,
            EmailMessage.job_id.is_not(None),
        )
        .order_by(EmailMessage.received_at.desc())
        .limit(1)
    )
    if earlier is not None:
        return earlier.company_id, earlier.job_id, "same email thread"
    company: Company | None = None
    reason = None
    domain = registrable_domain(sender_domain)
    if domain:
        owned = session.get(CompanyDomain, domain)
        if owned is not None:
            company = session.get(Company, owned.company_id)
        else:
            company = session.scalar(select(Company).where(Company.domain == domain).limit(1))
        reason = f"sender domain {domain}" if company else None
    if company is None and company_hint:
        company = find_company(session, company_hint)
        reason = f'company name "{company_hint}"' if company else None
    if company is None:
        return None, None, None
    rows = session.execute(
        select(Job.id, Job.title)
        .join(Application, and_(Application.job_id == Job.id, mine(session, Application.user_id)))
        .where(Job.company_id == company.id, Application.status.in_(_TRACKED))
    ).all()
    if len(rows) == 1:
        return company.id, rows[0][0], f"{reason}; only tracked job there"
    if rows and role_hint:
        target = normalize_title(role_hint)
        scored = sorted(
            ((name_similarity(normalize_title(title), target), jid) for jid, title in rows),
            reverse=True,
        )
        best, runner_up = scored[0], scored[1] if len(scored) > 1 else (0.0, None)
        if best[0] >= 85 and best[0] - runner_up[0] >= 10:
            return company.id, best[1], f'{reason}; title "{role_hint}"'
    if not rows and role_hint:
        # You often apply outside JobRadar: an untracked job at that company whose title
        # clearly matches, and only one such job (JR-P1-02).
        open_jobs = session.execute(
            select(Job.id, Job.title).where(
                Job.company_id == company.id, Job.merged_into_id.is_(None),
                Job.is_fixture.is_(False),
            )
        ).all()  # fmt: skip
        target = normalize_title(role_hint)
        hits = [jid for jid, title in open_jobs
                if name_similarity(normalize_title(title), target) >= 90]  # fmt: skip
        if len(hits) == 1:
            return company.id, hits[0], f'{reason}; title "{role_hint}" (not tracked yet)'
    return company.id, None, reason


def _status_of(session: Session, job_id: uuid.UUID | None) -> str | None:
    if job_id is None:
        return None
    return session.scalar(
        select(Application.status).where(
            Application.job_id == job_id, mine(session, Application.user_id)
        )
    )


def _view(session: Session, row: EmailMessage) -> EmailView:
    company = session.get(Company, row.company_id) if row.company_id else None
    job = session.get(Job, row.job_id) if row.job_id else None
    sender = f"{row.sender_name} <{row.sender_address}>" if row.sender_name else row.sender_address
    return EmailView(
        id=str(row.id), received_at=row.received_at, sender=sender,
        sender_domain=row.sender_domain, subject=row.subject, kind=row.kind,
        confidence=row.confidence, evidence=list(row.evidence or []), platform=row.platform,
        company_hint=row.company_hint, company_id=str(company.id) if company else None,
        company_name=company.name if company else None,
        job_id=str(job.id) if job else None, job_title=job.title if job else None,
        match_reason=row.match_reason, suggested_status=row.suggested_status,
        review_state=row.review_state, leads=list(row.leads or []), excerpt=row.excerpt,
        needs_action=row.needs_action, action_done_at=row.action_done_at,
        auto_status=row.auto_status, previous_status=row.previous_status,
        kind_source=row.kind_source, view=_inbox_view(row),
    )  # fmt: skip


def _inbox_view(row: EmailMessage) -> str:
    if row.review_state == "pending":
        return "review"
    if row.needs_action and row.action_done_at is None:
        return "action"
    return "processed"


def _third_party_sender(domain: str) -> bool:
    """Job boards send recruiters' messages under the recruiter's own name; that name is
    a third party's personal data and is not stored."""
    return platform_for(domain, ALERT_SENDERS) is not None
