"""Your data: export everything you own, and erase an account (M5.1).

Export (API-AUTH-17..19): a ZIP with one JSON file per user-owned table, your account
details and consents, and your original resumes. Secrets are never included: password
hashes, tokens and encrypted fields are left out by name and by type. The archive is
built on request, can be downloaded once within 7 days, and its file is then removed.

Erase (after API-AUTH-20's grace period): every user-owned row is deleted under the
user's own scope (so row-level security applies), resume files are removed, sessions
and sign-in methods are deleted, and the account row is kept only as an anonymous
tombstone so audit history still refers to a valid id.
"""

from __future__ import annotations

import io
import json
import re
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.errors import AppError, NotFoundError
from jobradar.application.resumes import ResumeService
from jobradar.infrastructure.db.models import (
    USER_OWNED,
    AppUser,
    Base,
    DataExport,
    EmailToken,
    EmployerSuggestion,
    JobReport,
    UserConsent,
    UserIdentity,
    WebSession,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id, user_scope
from jobradar.infrastructure.db.session import transaction

EXPORT_TTL = timedelta(days=7)
EXPORT_EVERY = timedelta(hours=1)  # one new export an hour (429 otherwise)
# Column names that hold secrets or key material: never exported.
SECRET = re.compile(r"(password|hash|token|secret|ciphertext|nonce|key_id|fingerprint)", re.I)


class ExportTooSoonError(AppError):
    code = "rate_limited"


class ExportGoneError(AppError):
    """Downloaded already, or older than 7 days (410)."""

    code = "token_expired"


@dataclass(frozen=True, slots=True)
class ExportView:
    id: str
    status: str
    created_at: datetime
    expires_at: datetime
    downloaded_at: datetime | None
    size_bytes: int | None
    tables: int | None


class AccountDataService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_dir: Path,
        resumes: ResumeService,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._dir = data_dir / "exports"
        self._resumes = resumes
        self._now = clock

    # ------------------------------------------------------------------ export

    def list_exports(self) -> list[ExportView]:
        with self._sessions() as session:
            rows = session.scalars(
                select(DataExport)
                .where(mine(session, DataExport.user_id))
                .order_by(DataExport.created_at.desc())
                .limit(10)
            ).all()
            return [_view(r) for r in rows]

    def request_export(self, actor: Actor) -> ExportView:
        """Build the archive now (it takes seconds for one user) and keep it 7 days."""
        now = self._now()
        with self._sessions() as session:
            recent = session.scalar(
                select(func.count())
                .select_from(DataExport)
                .where(
                    mine(session, DataExport.user_id),
                    DataExport.status != "failed",
                    DataExport.created_at > now - EXPORT_EVERY,
                )
            )
        if recent:
            raise ExportTooSoonError("You asked for an export in the last hour. Try again later.")
        export_id = uuid.uuid4()
        data, tables = self._build()
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self._file(export_id)
        path.write_bytes(data)
        path.chmod(0o600)
        with transaction(self._sessions) as session:
            row = DataExport(
                id=export_id,
                user_id=_uid(session),
                status="ready",
                created_at=now,
                expires_at=now + EXPORT_TTL,
                size_bytes=len(data),
                tables=tables,
            )
            session.add(row)
            session.flush()
            audit.record(session, actor, "account.export_created", "data_export",
                         str(export_id), size=len(data))  # fmt: skip
            return _view(row)

    def download(self, actor: Actor, export_id: str) -> tuple[str, bytes]:
        """The archive, once. Afterwards (or after 7 days) it answers 410."""
        eid = _id(export_id)
        now = self._now()
        with transaction(self._sessions) as session:
            row = session.scalar(
                select(DataExport)
                .where(DataExport.id == eid, mine(session, DataExport.user_id))
                .with_for_update()
            )
            if row is None:
                raise NotFoundError("No such export.")
            path = self._file(eid)
            if row.status != "ready" or row.expires_at <= now or not path.exists():
                raise ExportGoneError(
                    "This export was already downloaded or has expired. Ask for a new one."
                )
            data = path.read_bytes()
            row.status, row.downloaded_at = "downloaded", now
            audit.record(session, actor, "account.export_downloaded", "data_export", str(eid))
        path.unlink(missing_ok=True)
        return f"jobradar-export-{row.created_at:%Y%m%d}.zip", data

    def expire(self) -> int:
        """Remove archives past their 7 days (all users; maintenance)."""
        now = self._now()
        with transaction(self._sessions) as session:
            rows = session.scalars(
                select(DataExport).where(DataExport.status == "ready", DataExport.expires_at <= now)
            ).all()
            for r in rows:
                r.status = "expired"
                self._file(r.id).unlink(missing_ok=True)
            return len(rows)

    def _build(self) -> tuple[bytes, int]:
        buf = io.BytesIO()
        tables = 0
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            with self._sessions() as session:
                uid = _uid(session)
                user = session.get(AppUser, uid)
                account = {
                    "id": str(uid),
                    "email": user.email if user else None,
                    "display_name": user.display_name if user else None,
                    "timezone": user.timezone if user else None,
                    "country_code": user.country_code if user else None,
                    "created_at": user.created_at if user else None,
                }
                zf.writestr("account.json", _dump(account))
                cols = [c.name for c in UserConsent.__table__.columns]
                consents = [
                    _clean({c: getattr(r, c, None) for c in cols})
                    for r in session.scalars(select(UserConsent).where(UserConsent.user_id == uid))
                ]
                zf.writestr("consents.json", _dump(consents))
                for name in sorted(USER_OWNED):
                    table = Base.metadata.tables.get(name)
                    if table is None or "user_id" not in table.c:
                        continue
                    rows = session.execute(
                        select(table).where(mine(session, table.c.user_id))
                    ).mappings()
                    data = [_clean(dict(r)) for r in rows]
                    if data:
                        zf.writestr(f"data/{name}.json", _dump(data))
                        tables += 1
                for model in (EmployerSuggestion, JobReport):  # contributed, not RLS-owned
                    hidden = {"reviewed_by", "resolved_by"}
                    names = [c.name for c in model.__table__.columns if c.name not in hidden]
                    data = [
                        _clean({c: getattr(r, c) for c in names})
                        for r in session.scalars(select(model).where(model.user_id == uid))
                    ]
                    if data:
                        zf.writestr(f"data/{model.__tablename__}.json", _dump(data))
                        tables += 1
            for view in self._resumes.list_resumes():
                if not view.has_file:
                    continue
                try:
                    v, raw = self._resumes.original(view.id)
                except (NotFoundError, AppError):
                    continue
                ext = {"application/pdf": "pdf", "text/plain": "txt"}.get(v.mime_type, "docx")
                zf.writestr(f"resumes/{v.id}.{ext}", raw)
            zf.writestr("README.txt", README)
        return buf.getvalue(), tables

    # ------------------------------------------------------------------- erase

    def purge_user(self, user_id: uuid.UUID) -> int:
        """Erase one account's data (after the grace period). Returns rows removed."""
        removed = 0
        with user_scope(user_id):
            with self._sessions() as session:
                for eid in session.scalars(
                    select(DataExport.id).where(DataExport.user_id == user_id)
                ):
                    self._file(eid).unlink(missing_ok=True)
            for view in self._resumes.list_resumes():  # files too, not only rows
                self._resumes.delete(Actor(ActorKind.SYSTEM, "account-purge"), view.id)
                removed += 1
            with transaction(self._sessions) as session:
                for table in reversed(Base.metadata.sorted_tables):
                    if table.name in USER_OWNED and "user_id" in table.c:
                        res = session.execute(delete(table).where(table.c.user_id == user_id))
                        removed += res.rowcount or 0  # type: ignore[attr-defined]
                for contributed in (EmployerSuggestion, JobReport):  # rows stay, unlinked
                    res = session.execute(
                        update(contributed)
                        .where(contributed.user_id == user_id)
                        .values(user_id=None, note=None)
                    )
                    removed += res.rowcount or 0  # type: ignore[attr-defined]
                for model in (WebSession, UserIdentity, EmailToken):
                    res = session.execute(delete(model).where(model.user_id == user_id))
                    removed += res.rowcount or 0  # type: ignore[attr-defined]
                user = session.get(AppUser, user_id)
                if user is not None:
                    user.email = f"deleted+{user_id.hex}@deleted.invalid"
                    user.display_name = None
                    user.country_code = None
                    user.status = "deleted"
                audit.record(session, Actor(ActorKind.SYSTEM, "account-purge"),
                             "account.deleted", "user", str(user_id), rows=removed)  # fmt: skip
        return removed

    def _file(self, export_id: uuid.UUID) -> Path:
        return self._dir / f"{export_id.hex}.zip"


README = """Your JobRadar data
==================

account.json   your account details
consents.json  every privacy choice you made, with its time
data/*.json    one file per kind of record you own (profile, skills, applications,
               saved searches, matches, preferences, employer suggestions and job
               reports ...)
resumes/       the resume files you uploaded, as you uploaded them

Left out on purpose: passwords, sign-in tokens and anything stored encrypted. Shared
job listings are not yours, so only your own records about them are included.
"""


def _uid(session: Session) -> uuid.UUID:
    uid = scoped_user_id(session)
    if uid is None:
        raise NotFoundError("Sign in first.")
    return uid


def _id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise NotFoundError("No such export.") from None


def _clean(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in row.items():
        if SECRET.search(name) or isinstance(value, bytes | bytearray | memoryview):
            continue
        out[name] = value
    return out


def _plain(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    return str(value)


def _dump(value: Any) -> str:
    return json.dumps(value, default=_plain, ensure_ascii=False, indent=1)


def _view(r: DataExport) -> ExportView:
    return ExportView(
        str(r.id), r.status, r.created_at, r.expires_at, r.downloaded_at, r.size_bytes, r.tables
    )
