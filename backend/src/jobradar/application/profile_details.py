"""Personal and application details on the profile (JR-P1-05).

What lives where, so nothing is entered twice:

* Full name is the account's display name and the email is the sign-in address
  (``app_user``); they are shown here and the name can be edited here.
* Phone, city, country, current CTC, notice period and the default cover letter are
  columns of ``candidate_profile`` (0027). The first time they are read, an empty phone
  and city (and an empty name) are filled once from the approved profile file's contact
  block, so the owner does not retype them.
* Current designation and company are read from the current role in Experience.

CTC and notice period are private: only the signed-in owner can read them through this
service. They are never sent to an AI model, and Apply Assist never reads them:
a form gets them only from an answer the owner saved and approved (JR-P3-01). They
are not changes to the matching profile, so saving them does not bump the profile version
or rescore jobs.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ValidationFailedError
from jobradar.infrastructure.db.models import (
    AppUser,
    CandidateExperience,
    CandidateProfile,
    ProfileRevision,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.resume import reader


def chosen_name(display_name: str | None, email: str | None) -> str | None:
    """The display name, unless it is still the placeholder the account started with:
    the owner account begins with its sign-in name ("owner") as display name."""
    login = (email or "").partition("@")[0].casefold()
    if not display_name or display_name.casefold() == login:
        return None
    return display_name


CTC_PERIODS = ("year", "month")
COVER_LETTER_MAX = 20_000
FIELDS = ("full_name", "phone", "city", "country_code", "current_ctc_amount",
          "current_ctc_currency", "current_ctc_period", "notice_period_days",
          "notice_negotiable", "cover_letter_text")  # fmt: skip
# Fields that make the profile usable for applications; the rest are optional.
REQUIRED = ("full_name", "email", "phone", "city", "country_code", "current_designation")
OPTIONAL = ("current_ctc", "notice_period_days", "cover_letter_text")
_PHONE = re.compile(r"^\+?[0-9][0-9 ()\-.]{5,38}$")
_CODE2 = re.compile(r"^[A-Za-z]{2}$")
_CODE3 = re.compile(r"^[A-Za-z]{3}$")


class ProfileDetailsService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        read_text: Callable[[bytes], str] | None = None,
    ) -> None:
        self._sessions = sessions
        self._read_text = read_text or _read  # PDF, Word or plain text -> text

    def get(self) -> dict[str, Any]:
        with transaction(self._sessions) as session:
            user, prof = self._rows(session)
            self._import_once(session, user, prof)
            return _view(session, user, prof)

    def update(self, actor: Actor, changes: dict[str, Any]) -> dict[str, Any]:
        unknown = set(changes) - set(FIELDS)
        if unknown:
            raise ValidationFailedError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        if not changes:
            raise ValidationFailedError("Nothing to change.")
        clean = _clean(changes)
        with transaction(self._sessions) as session:
            user, prof = self._rows(session, lock=True)
            for name, value in clean.items():
                if name == "full_name":
                    user.display_name = value
                else:
                    setattr(prof, name, value)
            ctc = (prof.current_ctc_amount, prof.current_ctc_currency, prof.current_ctc_period)
            if any(x is None for x in ctc) and any(x is not None for x in ctc):
                raise ValidationFailedError(
                    "Current CTC needs an amount, a currency and annual or monthly "
                    "(or none of them)."
                )
            if "cover_letter_text" in clean:
                prof.cover_letter_updated_at = datetime.now(UTC)
            session.flush()
            # The audit names the fields only, never their values (CTC is private).
            audit.record(session, actor, "profile.details_updated", "candidate_profile", None,
                         fields=sorted(clean))  # fmt: skip
            return _view(session, user, prof)

    def cover_letter_from_file(self, actor: Actor, data: bytes) -> dict[str, Any]:
        """Read a .txt, .docx or .pdf cover letter and save its text as the default."""
        text = self._read_text(data).strip()
        if len(text) > COVER_LETTER_MAX:
            raise ValidationFailedError(
                f"The cover letter is longer than {COVER_LETTER_MAX:,} characters."
            )
        return self.update(actor, {"cover_letter_text": text})

    # ----------------------------------------------------------------- helpers

    def _rows(self, session: Session, *, lock: bool = False) -> tuple[AppUser, CandidateProfile]:
        uid = scoped_user_id(session)
        if uid is None:
            raise ValidationFailedError("A profile belongs to a user; no user is signed in.")
        uq = select(AppUser).where(AppUser.id == uid)
        pq = select(CandidateProfile).where(mine(session, CandidateProfile.user_id))
        if lock:
            uq, pq = uq.with_for_update(), pq.with_for_update()
        user = session.scalar(uq)
        if user is None:
            raise ValidationFailedError("No such user.")
        prof = session.scalar(pq)
        if prof is None:
            prof = CandidateProfile(user_id=uid, version=0, status="draft", field_provenance={})
            session.add(prof)
            session.flush()
        return user, prof

    @staticmethod
    def _import_once(session: Session, user: AppUser, prof: CandidateProfile) -> None:
        """Copy name, phone and city from the approved profile file, once."""
        if prof.details_imported_at is not None:
            return
        row = session.scalar(
            select(ProfileRevision)
            .where(ProfileRevision.status == "approved")
            .order_by(ProfileRevision.revision.desc())
            .limit(1)
        )
        contact = dict(((row.data if row else None) or {}).get("contact") or {})
        name = " ".join(str(contact.get("name") or "").split())[:120]
        phone = " ".join(str(contact.get("phone") or "").split())[:40]
        city = " ".join(str(contact.get("location") or "").split())[:120]
        if name and not chosen_name(user.display_name, user.email):
            user.display_name = name
        if phone and not prof.phone and _PHONE.match(phone):
            prof.phone = phone
        if city and not prof.city:
            prof.city = city
        prof.details_imported_at = datetime.now(UTC)
        session.flush()


def _clean(changes: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in changes.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            if name == "full_name":
                raise ValidationFailedError("Full name can't be empty.")
            out[name] = None
            continue
        if name in ("full_name", "city"):
            text = " ".join(str(value).split()) if isinstance(value, str) else None
            limit = 120
            if text is None or len(text) > limit:
                raise ValidationFailedError(f"{name} must be text of at most {limit} characters.")
            out[name] = text
        elif name == "phone":
            if not isinstance(value, str) or not _PHONE.match(value.strip()):
                raise ValidationFailedError(
                    "Phone must be digits, with an optional + and spaces, dashes or brackets."
                )
            out[name] = " ".join(value.split())
        elif name == "country_code":
            if not isinstance(value, str) or not _CODE2.match(value.strip()):
                raise ValidationFailedError("Country is a 2-letter code, such as IN.")
            out[name] = value.strip().upper()
        elif name == "current_ctc_currency":
            if not isinstance(value, str) or not _CODE3.match(value.strip()):
                raise ValidationFailedError("Currency is a 3-letter code, such as INR.")
            out[name] = value.strip().upper()
        elif name == "current_ctc_period":
            if value not in CTC_PERIODS:
                raise ValidationFailedError("Pay period is year or month.")
            out[name] = value
        elif name == "current_ctc_amount":
            out[name] = _money(value)
        elif name == "notice_period_days":
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 365:
                raise ValidationFailedError("Notice period is a whole number of days, 0-365.")
            out[name] = value
        elif name == "notice_negotiable":
            if not isinstance(value, bool):
                raise ValidationFailedError("notice_negotiable must be true or false.")
            out[name] = value
        elif name == "cover_letter_text":
            if not isinstance(value, str) or len(value) > COVER_LETTER_MAX:
                raise ValidationFailedError(
                    f"The cover letter is text of at most {COVER_LETTER_MAX:,} characters."
                )
            out[name] = value.replace("\r\n", "\n").strip()
    return out


def _read(data: bytes) -> str:
    """The text of a .txt, .docx or .pdf file, with the resume reader's checks."""
    try:
        return reader.read(data).text
    except reader.ResumeRejected as exc:
        raise ValidationFailedError(str(exc).replace("resume", "cover letter")) from None


def _money(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise ValidationFailedError("Current CTC must be a number.")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValidationFailedError("Current CTC must be a number.") from None
    if not amount.is_finite() or amount <= 0 or amount >= Decimal("1e12"):
        raise ValidationFailedError("Current CTC must be above 0.")
    return amount.quantize(Decimal("0.01"))


def _current_role(session: Session) -> CandidateExperience | None:
    rows = session.scalars(
        select(CandidateExperience)
        .where(
            mine(session, CandidateExperience.user_id),
            CandidateExperience.removed_by_user.is_(False),
        )
        .order_by(CandidateExperience.position)
    ).all()
    current = [r for r in rows if r.is_current]
    if current:
        return current[0]
    dated = [r for r in rows if r.end_month]
    return max(dated, key=lambda r: r.end_month or "") if dated else (rows[0] if rows else None)


def _view(session: Session, user: AppUser, prof: CandidateProfile) -> dict[str, Any]:
    role = _current_role(session)
    amount = prof.current_ctc_amount
    view: dict[str, Any] = {
        "full_name": user.display_name,
        "email": user.email,
        "phone": prof.phone,
        "city": prof.city,
        "country_code": prof.country_code,
        "current_designation": role.title if role else None,
        "current_company": role.employer_name if role else None,
        "current_role_is_current": bool(role and role.is_current),
        "current_ctc": None
        if amount is None
        else {
            "amount": str(amount),
            "currency": prof.current_ctc_currency,
            "period": prof.current_ctc_period,
        },
        "notice_period_days": prof.notice_period_days,
        "notice_negotiable": prof.notice_negotiable,
        "cover_letter_text": prof.cover_letter_text,
        "cover_letter_updated_at": prof.cover_letter_updated_at,
    }
    view["completeness"] = {
        "required": {k: _filled(view, k) for k in REQUIRED},
        "optional": {k: _filled(view, k) for k in OPTIONAL},
    }
    return view


def _filled(view: dict[str, Any], key: str) -> bool:
    value = view.get(key)
    return value is not None and value != ""
