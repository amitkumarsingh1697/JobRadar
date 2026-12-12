"""The career profile: build it from a resume, review, edit and confirm it (PRD-PROFILE-*).

* **From a resume** (:meth:`CareerService.apply_resume`): the newest extraction of a
  resume fills empty fields and adds skills and entries the profile does not have, all
  as ``resume_extracted`` with the extractor's confidence. It never overwrites a fact the
  user entered or confirmed, never brings back an item the user removed, and refreshes
  only facts that are still unconfirmed. It answers with what changed (a diff).
* **Edits** are ``user_entered``. Header edits need the version the user saw
  (``expected_version``; 409 ``stale_revision`` otherwise, PRD-PROFILE-005).
* **Removing** an item marks it ``removed_by_user`` (sticky across resumes, TC-PRO-04).
* **Confirm** needs a job or the total experience and three verified skills. It marks the
  reviewed header fields and entries ``user_confirmed`` and sets ``status=confirmed``.
* Every change raises ``version`` by one and keeps a snapshot of the profile in
  ``candidate_profile_version`` (history, PRD-PROFILE-007). Matching reads the version
  into ``job_match.profile_version`` once the new matching lands (M3.4).
* All queries name the user (``scope.mine``): the personal edition's connection owns the
  tables, so row-level security does not filter it.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from jobradar.domain import career
from jobradar.domain import taxonomy as tax
from jobradar.domain.preferences import Preferences
from jobradar.infrastructure.db.models import (
    CandidateCertification,
    CandidateEducation,
    CandidateExperience,
    CandidateProfile,
    CandidateProfileVersion,
    CandidateProject,
    CandidateSkill,
    PreferenceRevision,
    Resume,
    ResumeExtraction,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

SECTION_MODELS: dict[str, Any] = {
    "experience": CandidateExperience,
    "education": CandidateEducation,
    "certifications": CandidateCertification,
    "projects": CandidateProject,
}
# Fields a user may set per section, and their maximum length (None: not text).
SECTION_FIELDS: dict[str, dict[str, int | None]] = {
    "experience": {"employer_name": 200, "title": 200, "start_month": None, "end_month": None,
                   "is_current": None, "location": 120, "description": 5000, "team_size": None,
                   "is_internship": None},
    "education": {"institution": 200, "degree": 120, "field": 120, "start_year": None,
                  "end_year": None, "grade": 40},
    "certifications": {"name": 200, "issuer": 120, "issued_on": None, "expires_on": None,
                       "credential_url": 500},
    "projects": {"name": 200, "description": 5000, "url": 500},
}  # fmt: skip
REQUIRED = {"certifications": ("name",), "projects": ("name",)}


class StaleRevisionError(ConflictError):
    code = "stale_revision"

    def __init__(self, current: int) -> None:
        super().__init__(f"The profile changed (now version {current}). Reload and try again.")
        self.current = current


class ProfileIncompleteError(AppError):
    code = "validation_failed"


@dataclass(frozen=True, slots=True)
class ApplyResult:
    version: int
    added: dict[str, list[str]]  # section -> labels of new items
    updated: dict[str, list[str]]  # section -> labels refreshed (still unconfirmed)
    kept: int  # items left alone because the user entered, confirmed or removed them
    header: list[str]  # header fields filled or refreshed
    dropped: dict[str, list[str]] = field(default_factory=dict)  # stale readings removed


def _num(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, list):
        return [_num(v) for v in value]
    return value


def _row(obj: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    return {f: _num(getattr(obj, f)) for f in fields}


SKILL_MERGED = ("raw_name", "category", "tier", "years", "last_used_year", "evidence",
                "confidence")  # fmt: skip
FACT_FIELDS = ("id", "provenance", "confidence", "source_resume_id")
SKILL_FIELDS = (*FACT_FIELDS, "skill_id", "raw_name", "category", "tier", "years",
                "last_used_year", "evidence")  # fmt: skip
VIEW_FIELDS: dict[str, tuple[str, ...]] = {
    "experience": (*FACT_FIELDS, "employer_name", "title", "start_month", "end_month",
                   "is_current", "date_precision", "location", "description", "achievements",
                   "team_size", "is_internship", "position"),
    "education": (*FACT_FIELDS, "institution", "degree", "field", "start_year", "end_year",
                  "grade"),
    "certifications": (*FACT_FIELDS, "name", "issuer", "issued_on", "expires_on",
                       "credential_url"),
    "projects": (*FACT_FIELDS, "name", "description", "metrics", "url"),
}  # fmt: skip


class CareerService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        taxonomy: Callable[[], tax.Taxonomy] = tax.load,
        on_change: Callable[[Session], None] | None = None,
    ) -> None:
        self._sessions = sessions
        self._taxonomy = taxonomy
        self._on_change = on_change  # queues a rescore in the same transaction (M3.4c)

    # ------------------------------------------------------------------ reads

    def profile(self) -> dict[str, Any]:
        """The whole profile with provenance per field (API-PRO-01)."""
        with self._sessions() as session, session.begin():
            return self._view(session, self._profile(session, create=False))

    def history(self) -> list[dict[str, Any]]:
        with self._sessions() as session, session.begin():
            rows = session.execute(
                select(CandidateProfileVersion.version, CandidateProfileVersion.note,
                       CandidateProfileVersion.created_at)
                .where(mine(session, CandidateProfileVersion.user_id))
                .order_by(CandidateProfileVersion.version.desc())
            ).all()  # fmt: skip
            return [{"version": v, "note": n, "created_at": at} for v, n, at in rows]

    def version_snapshot(self, version: int) -> dict[str, Any]:
        with self._sessions() as session, session.begin():
            row = session.scalar(
                select(CandidateProfileVersion).where(
                    mine(session, CandidateProfileVersion.user_id),
                    CandidateProfileVersion.version == version,
                )
            )
            if row is None:
                raise NotFoundError("No such profile version.")
            return dict(row.snapshot)

    # --------------------------------------------------------- from a resume

    def apply_resume(self, actor: Actor, resume_id: str | None = None) -> ApplyResult:
        """Merge a resume's newest extraction into the profile (the primary by default)."""
        t = self._taxonomy()
        with transaction(self._sessions) as session:
            resume = self._resume(session, resume_id)
            ext = session.scalar(
                select(ResumeExtraction)
                .where(mine(session, ResumeExtraction.user_id),
                       ResumeExtraction.resume_id == resume.id)
                .order_by(ResumeExtraction.created_at.desc())
                .limit(1)
            )  # fmt: skip
            if ext is None or ext.status == "failed":
                raise ValidationFailedError("Nothing could be read from this resume.")
            draft = career.facts_from_extraction(ext.result, t)
            prof = self._profile(session, create=True)
            added: dict[str, list[str]] = {}
            updated: dict[str, list[str]] = {}
            dropped: dict[str, list[str]] = {}
            kept = 0
            header: list[str] = []
            prov = dict(prof.field_provenance or {})
            for name, (value, conf) in draft.header.items():
                current = prov.get(name, {}).get("provenance")
                if current in career.VERIFIED:
                    kept += 1
                    continue
                if getattr(prof, name) != value or current is None:
                    setattr(prof, name, value)
                    prov[name] = {"provenance": "resume_extracted", "confidence": conf,
                                  "source_ref": str(resume.id)}  # fmt: skip
                    header.append(name)
            prof.field_provenance = prov
            prof.source_resume_id = resume.id
            # Skills: one row per taxonomy skill.
            existing = {
                s.skill_id: s
                for s in session.scalars(
                    select(CandidateSkill).where(
                        mine(session, CandidateSkill.user_id), CandidateSkill.skill_id.is_not(None)
                    )
                )
            }
            for s in draft.skills:
                row = existing.get(s["skill_id"])
                fields = {k: s[k] for k in SKILL_MERGED}
                if row is None:
                    session.add(CandidateSkill(
                        user_id=prof.user_id, skill_id=s["skill_id"], provenance="resume_extracted",
                        source_resume_id=resume.id, **fields,
                    ))  # fmt: skip
                    added.setdefault("skills", []).append(s["raw_name"])
                elif row.removed_by_user or row.provenance in career.VERIFIED:
                    kept += 1
                else:
                    for k, v in fields.items():
                        setattr(row, k, v)
                    row.source_resume_id = resume.id
                    updated.setdefault("skills", []).append(s["raw_name"])
            for section, items in (("experience", draft.experience),
                                   ("education", draft.education),
                                   ("certifications", draft.certifications)):  # fmt: skip
                model = SECTION_MODELS[section]
                rows = session.scalars(select(model).where(mine(session, model.user_id))).all()
                by_key = {career.entry_key(section, _row(r, VIEW_FIELDS[section]) | {
                    "start_month": getattr(r, "start_month", None)}): r for r in rows}  # fmt: skip
                for item in items:
                    key = career.entry_key(section, item)
                    label = _label(section, item)
                    row = by_key.get(key)
                    if row is None:
                        new = model(user_id=prof.user_id, provenance="resume_extracted",
                                    source_resume_id=resume.id, **item)  # fmt: skip
                        session.add(new)
                        by_key[key] = new
                        added.setdefault(section, []).append(label)
                    elif row.removed_by_user or row.provenance in career.VERIFIED:
                        kept += 1
                    else:
                        for k, v in item.items():
                            setattr(row, k, v)
                        row.source_resume_id = resume.id
                        updated.setdefault(section, []).append(label)
                # M3.4g: an earlier reading of this same resume that the new reading no
                # longer gives (a reader fix) is dropped, unless the user touched it.
                fresh = {career.entry_key(section, item) for item in items}
                for key, row in list(by_key.items()):
                    if (
                        key not in fresh
                        and row.provenance == "resume_extracted"
                        and row.source_resume_id == resume.id
                        and not row.removed_by_user
                        and row in rows
                    ):
                        session.delete(row)
                        dropped.setdefault(section, []).append(
                            _label(section, _row(row, VIEW_FIELDS[section]))
                        )
            session.flush()
            changed = bool(added or updated or header or dropped)
            if changed:
                self._bump(session, prof, f"Read from resume {resume.label}"[:200])
            audit.record(
                session, actor, "profile.resume_applied", "resume", str(resume.id),
                added=sum(len(v) for v in added.values()),
                updated=sum(len(v) for v in updated.values()), kept=kept,
            )  # fmt: skip
            return ApplyResult(prof.version, added, updated, kept, header, dropped)

    # ------------------------------------------------------------------ header

    def update(
        self, actor: Actor, expected_version: int, changes: dict[str, Any]
    ) -> dict[str, Any]:
        """Edit header fields (API-PRO-02); each becomes ``user_entered``."""
        unknown = set(changes) - set(career.HEADER_FIELDS)
        if unknown:
            raise ValidationFailedError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        _check_header(changes)
        with transaction(self._sessions) as session:
            prof = self._profile(session, create=True, lock=True)
            if prof.version != expected_version:
                raise StaleRevisionError(prof.version)
            prov = dict(prof.field_provenance or {})
            for name, value in changes.items():
                setattr(prof, name, value)
                prov[name] = {"provenance": "user_entered", "confidence": None,
                              "source_ref": None}  # fmt: skip
            prof.field_provenance = prov
            self._bump(session, prof, "Edited " + ", ".join(sorted(changes))[:190])
            audit.record(session, actor, "profile.updated", "candidate_profile", None,
                         fields=sorted(changes))  # fmt: skip
            return self._view(session, prof)

    def set_links(
        self, actor: Actor, expected_version: int, links: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Replace the profile links (M4.6b): portfolio, GitHub, LinkedIn and so on."""
        try:
            clean = career.clean_links(links)
        except career.LinkError as exc:
            raise ValidationFailedError(str(exc)) from None
        with transaction(self._sessions) as session:
            prof = self._profile(session, create=True, lock=True)
            if prof.version != expected_version:
                raise StaleRevisionError(prof.version)
            prof.links = clean
            self._bump(session, prof, "Edited links")
            audit.record(session, actor, "profile.links_updated", "candidate_profile", None,
                         count=len(clean))  # fmt: skip
            return self._view(session, prof)

    def confirm(self, actor: Actor) -> dict[str, Any]:
        """Mark the reviewed profile confirmed (API-PRO-03)."""
        with transaction(self._sessions) as session:
            prof = self._profile(session, create=True, lock=True)
            jobs = session.scalar(
                select(func.count())
                .select_from(CandidateExperience)
                .where(
                    mine(session, CandidateExperience.user_id),
                    CandidateExperience.removed_by_user.is_(False),
                )
            )
            verified = session.scalar(
                select(func.count())
                .select_from(CandidateSkill)
                .where(
                    mine(session, CandidateSkill.user_id),
                    CandidateSkill.removed_by_user.is_(False),
                    CandidateSkill.provenance.in_(career.VERIFIED),
                )
            )
            missing = career.can_confirm(
                total_experience_months=prof.total_experience_months,
                experience_entries=jobs or 0, verified_skills=verified or 0,
            )  # fmt: skip
            if missing:
                raise ProfileIncompleteError(" ".join(missing))
            prov = dict(prof.field_provenance or {})
            for name in career.HEADER_FIELDS:
                entry = prov.get(name)
                if entry and entry.get("provenance") in ("resume_extracted", "ai_inferred"):
                    prov[name] = {**entry, "provenance": "user_confirmed"}
            prof.field_provenance = prov
            models: tuple[Any, ...] = (CandidateExperience, CandidateEducation,
                                       CandidateCertification, CandidateProject)  # fmt: skip
            for model in models:
                for row in session.scalars(
                    select(model).where(
                        mine(session, model.user_id),
                        model.removed_by_user.is_(False),
                        model.provenance.in_(("resume_extracted", "ai_inferred")),
                    )
                ):
                    row.provenance = "user_confirmed"
            prof.status = "confirmed"
            prof.confirmed_at = datetime.now(UTC)
            self._bump(session, prof, "Confirmed")
            audit.record(session, actor, "profile.confirmed", "candidate_profile", None,
                         version=prof.version)  # fmt: skip
            return self._view(session, prof)

    # ------------------------------------------------------------------ skills

    def add_skill(
        self, actor: Actor, name: str, *, tier: str = "secondary", years: float | None = None
    ) -> dict[str, Any]:
        name = " ".join(name.split())[:100]
        if not name:
            raise ValidationFailedError("Give the skill a name.")
        _check_skill(tier, years)
        skill = career.skill_for(name, self._taxonomy())
        with transaction(self._sessions) as session:
            prof = self._profile(session, create=True)
            q = select(CandidateSkill).where(mine(session, CandidateSkill.user_id))
            if skill is not None:
                q = q.where(CandidateSkill.skill_id == skill.id)
            else:
                q = q.where(CandidateSkill.skill_id.is_(None),
                            func.lower(CandidateSkill.raw_name) == name.lower())  # fmt: skip
            row = session.scalar(q)
            if row is not None and not row.removed_by_user:
                raise ConflictError(f"{row.raw_name} is already on your profile.")
            if row is None:
                row = CandidateSkill(user_id=prof.user_id, skill_id=skill.id if skill else None)
                session.add(row)
            row.raw_name = skill.name if skill else name
            row.category = skill.category if skill else None
            row.tier, row.years = tier, _years(years)
            row.provenance, row.confidence, row.removed_by_user = "user_entered", None, False
            row.evidence = None
            session.flush()
            self._bump(session, prof, f"Added skill {row.raw_name}"[:200])
            audit.record(session, actor, "profile.skill_added", "candidate_skill", str(row.id))
            return _row(row, SKILL_FIELDS)

    def edit_skill(
        self, actor: Actor, skill_row_id: str, *, tier: str | None = None,
        years: float | None = None, clear_years: bool = False,
    ) -> dict[str, Any]:  # fmt: skip
        _check_skill(tier or "secondary", years)
        with transaction(self._sessions) as session:
            row = self._item(session, CandidateSkill, skill_row_id)
            if tier is not None:
                row.tier = tier
            if years is not None or clear_years:
                row.years = _years(years)
            row.provenance, row.confidence = "user_entered", None
            session.flush()
            self._bump(session, self._profile(session, create=True), f"Edited {row.raw_name}"[:200])
            audit.record(session, actor, "profile.skill_edited", "candidate_skill", str(row.id))
            return _row(row, SKILL_FIELDS)

    def review_skills(
        self, actor: Actor, *, confirm: list[str] | None = None, reject: list[str] | None = None,
        confirm_high_confidence: bool = False,
    ) -> dict[str, int]:  # fmt: skip
        """Bulk confirm or reject skills (API-PRO-08)."""
        confirm_ids = {_uuid(i) for i in confirm or []}
        reject_ids = {_uuid(i) for i in reject or []}
        if confirm_ids & reject_ids:
            raise ValidationFailedError("A skill cannot be both confirmed and rejected.")
        with transaction(self._sessions) as session:
            rows = session.scalars(
                select(CandidateSkill).where(
                    mine(session, CandidateSkill.user_id),
                    CandidateSkill.removed_by_user.is_(False),
                )
            ).all()
            by_id = {r.id: r for r in rows}
            if not (confirm_ids | reject_ids) <= set(by_id):
                raise NotFoundError("One or more skills are not on your profile.")
            done = {"confirmed": 0, "rejected": 0}
            for r in rows:
                high = (confirm_high_confidence and r.provenance == "resume_extracted"
                        and r.confidence is not None
                        and float(r.confidence) >= career.USABLE_CONFIDENCE)  # fmt: skip
                if r.id in reject_ids:
                    r.removed_by_user = True
                    done["rejected"] += 1
                elif (r.id in confirm_ids or high) and r.provenance not in career.VERIFIED:
                    r.provenance = "user_confirmed"
                    done["confirmed"] += 1
            if done["confirmed"] or done["rejected"]:
                session.flush()
                self._bump(session, self._profile(session, create=True), "Reviewed skills")
            audit.record(session, actor, "profile.skills_reviewed", "candidate_profile", None,
                         **done)  # fmt: skip
            return done

    def skills(self) -> list[dict[str, Any]]:
        with self._sessions() as session, session.begin():
            return self._skills(session)

    # ---------------------------------------------------------------- sections

    def add_entry(self, actor: Actor, section: str, values: dict[str, Any]) -> dict[str, Any]:
        model = _model(section)
        clean = _check_entry(section, values, partial=False)
        with transaction(self._sessions) as session:
            prof = self._profile(session, create=True)
            if section == "experience":
                clean["date_precision"] = "month" if clean.get("start_month") else "unknown"
                last = session.scalar(
                    select(func.max(CandidateExperience.position)).where(
                        mine(session, CandidateExperience.user_id)
                    )
                )
                clean["position"] = (last or 0) + 1
            row = model(user_id=prof.user_id, provenance="user_entered", **clean)
            session.add(row)
            session.flush()
            self._bump(session, prof, f"Added {section} {_label(section, clean)}"[:200])
            audit.record(session, actor, f"profile.{section}_added", section, str(row.id))
            return _row(row, VIEW_FIELDS[section])

    def edit_entry(
        self, actor: Actor, section: str, entry_id: str, values: dict[str, Any]
    ) -> dict[str, Any]:
        model = _model(section)
        clean = _check_entry(section, values, partial=True)
        with transaction(self._sessions) as session:
            row = self._item(session, model, entry_id)
            merged = _row(row, VIEW_FIELDS[section]) | clean
            _check_dates(section, merged)
            for k, v in clean.items():
                setattr(row, k, v)
            row.provenance, row.confidence = "user_entered", None
            session.flush()
            self._bump(session, self._profile(session, create=True), f"Edited {section}")
            audit.record(session, actor, f"profile.{section}_edited", section, str(row.id))
            return _row(row, VIEW_FIELDS[section])

    def remove(self, actor: Actor, section: str, entry_id: str) -> None:
        """Remove a skill or an entry. It stays hidden, so a resume will not re-add it."""
        model = CandidateSkill if section == "skills" else _model(section)
        with transaction(self._sessions) as session:
            row = self._item(session, model, entry_id)
            row.removed_by_user = True
            session.flush()
            self._bump(session, self._profile(session, create=True), f"Removed from {section}")
            audit.record(session, actor, f"profile.{section}_removed", section, str(row.id))

    # ---------------------------------------------------------------- backfill

    def backfill_from_preferences(self) -> int:
        """Personal edition upgrade: today's profile skills become the owner's skills.

        Runs once (only while the owner has no skills), so ``db upgrade`` can call it
        every time. ``core_skills`` become primary. Returns the number of skills written.
        """
        t = self._taxonomy()
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if uid is None:
                return 0
            has = session.scalar(
                select(func.count())
                .select_from(CandidateSkill)
                .where(mine(session, CandidateSkill.user_id))
            )
            if has:
                return 0
            body = session.scalar(
                select(PreferenceRevision.body).where(
                    mine(session, PreferenceRevision.user_id), PreferenceRevision.is_current
                )
            )
            if not body:
                return 0
            prefs = Preferences.model_validate(body)
            core = {n.casefold() for n in prefs.profile.core_skills}
            names = list(dict.fromkeys([*prefs.profile.core_skills, *prefs.profile.skills]))
            prof = self._profile(session, create=True)
            seen: set[Any] = set()
            written = 0
            for name in names:
                clean = " ".join(name.split())[:100]
                if not clean:
                    continue
                skill = career.skill_for(clean, t)
                key = skill.id if skill else clean.casefold()
                if key in seen:
                    continue
                seen.add(key)
                session.add(CandidateSkill(
                    user_id=prof.user_id, skill_id=skill.id if skill else None,
                    raw_name=skill.name if skill else clean,
                    category=skill.category if skill else None,
                    tier="primary" if name.casefold() in core else "secondary",
                    provenance="user_entered", evidence="Imported from your preferences",
                ))  # fmt: skip
                written += 1
            if written:
                session.flush()
                self._bump(session, prof, "Imported skills from preferences")
            return written

    def backfill_experience_from_preferences(self) -> int | None:
        """Personal edition: the years in today's preferences become the profile's total
        experience, when the profile has none (M3.4e). Returns the months written, or
        None when nothing changed. Safe to call on every ``db upgrade``."""
        with transaction(self._sessions) as session:
            if scoped_user_id(session) is None:
                return None
            body = session.scalar(
                select(PreferenceRevision.body).where(
                    mine(session, PreferenceRevision.user_id), PreferenceRevision.is_current
                )
            )
            if not body:
                return None
            prof = self._profile(session, create=True, lock=True)
            if prof.total_experience_months is not None:
                return None
            months = round(Preferences.model_validate(body).experience.target_years * 12)
            prof.total_experience_months = months
            prov = dict(prof.field_provenance or {})
            prov["total_experience_months"] = {"provenance": "user_entered", "confidence": None,
                                               "source_ref": "preferences.experience"}  # fmt: skip
            prof.field_provenance = prov
            self._bump(session, prof, "Imported total experience from preferences")
            return months

    # ---------------------------------------------------------------- helpers

    def _profile(self, session: Session, *, create: bool, lock: bool = False) -> CandidateProfile:
        q = select(CandidateProfile).where(mine(session, CandidateProfile.user_id))
        if lock:
            q = q.with_for_update()
        prof = session.scalar(q)
        if prof is None:
            uid = scoped_user_id(session)
            if uid is None:
                raise ValidationFailedError("A profile belongs to a user; no user is signed in.")
            prof = CandidateProfile(user_id=uid, version=0, status="draft", field_provenance={})
            if create:
                session.add(prof)
                session.flush()
        return prof

    def _resume(self, session: Session, resume_id: str | None) -> Resume:
        q = select(Resume).where(mine(session, Resume.user_id))
        q = q.where(Resume.id == _uuid(resume_id)) if resume_id else q.where(Resume.is_primary)
        row = session.scalar(q)
        if row is None:
            raise NotFoundError("No such resume." if resume_id else "Upload a resume first.")
        return row

    @staticmethod
    def _item(session: Session, model: Any, item_id: str) -> Any:
        row = session.scalar(
            select(model).where(
                mine(session, model.user_id), model.id == _uuid(item_id),
                model.removed_by_user.is_(False),
            )
        )  # fmt: skip
        if row is None:
            raise NotFoundError("Not on your profile.")
        return row

    def _skills(self, session: Session) -> list[dict[str, Any]]:
        rows = session.scalars(
            select(CandidateSkill)
            .where(mine(session, CandidateSkill.user_id), CandidateSkill.removed_by_user.is_(False))
            .order_by(CandidateSkill.tier, CandidateSkill.raw_name)
        ).all()
        return [_row(r, SKILL_FIELDS) | {"verified": r.provenance in career.VERIFIED}
                for r in rows]  # fmt: skip

    def _view(self, session: Session, prof: CandidateProfile) -> dict[str, Any]:
        prov = prof.field_provenance or {}
        header = {
            name: {
                "value": _num(getattr(prof, name)),
                "provenance": prov.get(name, {}).get("provenance", "unknown"),
                "confidence": prov.get(name, {}).get("confidence"),
                "verified": prov.get(name, {}).get("provenance") in career.VERIFIED,
            }
            for name in career.HEADER_FIELDS
        }
        sections: dict[str, list[dict[str, Any]]] = {}
        for section, model in SECTION_MODELS.items():
            order = model.position if section == "experience" else model.created_at
            rows = session.scalars(
                select(model)
                .where(mine(session, model.user_id), model.removed_by_user.is_(False))
                .order_by(order)
            ).all()
            sections[section] = [
                _row(r, VIEW_FIELDS[section]) | {"verified": r.provenance in career.VERIFIED}
                for r in rows
            ]
        return {
            "version": prof.version,
            "status": prof.status,
            "confirmed_at": _num(prof.confirmed_at),
            "source_resume_id": _num(prof.source_resume_id),
            "fields": header,
            "links": list(prof.links or []),
            "skills": self._skills(session),
            **sections,
        }

    def _bump(self, session: Session, prof: CandidateProfile, note: str) -> None:
        if prof not in session:
            session.add(prof)
        prof.version += 1
        session.flush()
        session.add(CandidateProfileVersion(
            user_id=prof.user_id, version=prof.version, snapshot=self._view(session, prof),
            note=note,
        ))  # fmt: skip
        session.flush()
        if self._on_change is not None:
            self._on_change(session)


# -------------------------------------------------------------------- validation


def _uuid(value: str | None) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise NotFoundError("Not on your profile.") from None


def _model(section: str) -> Any:
    if section not in SECTION_MODELS:
        raise NotFoundError(f"No profile section {section!r}.")
    return SECTION_MODELS[section]


def _label(section: str, item: dict[str, Any]) -> str:
    if section == "experience":
        return " at ".join(str(v) for v in (item.get("title"), item.get("employer_name")) if v)
    if section == "education":
        return ", ".join(str(v) for v in (item.get("degree"), item.get("institution")) if v)
    return str(item.get("name") or "")


def _years(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(round(float(value), 1)))


def _check_skill(tier: str, years: float | None) -> None:
    if tier not in ("primary", "secondary"):
        raise ValidationFailedError("Tier is primary or secondary.")
    if years is not None and not 0 <= years <= 60:
        raise ValidationFailedError("Years must be between 0 and 60.")


def _check_header(changes: dict[str, Any]) -> None:
    for name in ("total_experience_months", "relevant_experience_months"):
        v = changes.get(name)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 720):
            raise ValidationFailedError(f"{name} must be a whole number of months (0–720).")
    v = changes.get("team_size_managed_max")
    if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 10000):
        raise ValidationFailedError("team_size_managed_max must be between 0 and 10000.")
    if changes.get("seniority_level") not in (None, *career.SENIORITY_LEVELS):
        raise ValidationFailedError("Unknown seniority level.")
    if changes.get("leadership_level") not in (None, *career.LEADERSHIP_LEVELS):
        raise ValidationFailedError("Unknown leadership level.")
    for name, limit in (("headline", 200), ("summary", 5000)):
        v = changes.get(name)
        if v is not None and (not isinstance(v, str) or len(v) > limit):
            raise ValidationFailedError(f"{name} must be text of at most {limit} characters.")


def _check_entry(section: str, values: dict[str, Any], *, partial: bool) -> dict[str, Any]:
    allowed = SECTION_FIELDS[section]
    unknown = set(values) - set(allowed)
    if unknown:
        raise ValidationFailedError(f"Unknown fields: {', '.join(sorted(unknown))}.")
    clean: dict[str, Any] = {}
    for name, value in values.items():
        limit = allowed[name]
        if value is None:
            clean[name] = None
        elif limit is not None:
            if not isinstance(value, str):
                raise ValidationFailedError(f"{name} must be text.")
            text = " ".join(value.split()) if limit <= 500 else value.strip()
            if len(text) > limit:
                raise ValidationFailedError(f"{name} is longer than {limit} characters.")
            clean[name] = text or None
        elif name in ("start_month", "end_month", "issued_on", "expires_on"):
            parsed = _date(value)
            clean[name] = parsed.replace(day=1) if name.endswith("_month") else parsed
        elif name in ("is_current", "is_internship"):
            if not isinstance(value, bool):
                raise ValidationFailedError(f"{name} must be true or false.")
            clean[name] = value
        else:  # whole numbers: team_size, start_year, end_year
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValidationFailedError(f"{name} must be a whole number.")
            clean[name] = value
    for name in ("credential_url", "url"):
        url = clean.get(name)
        if url and not str(url).startswith("https://"):
            raise ValidationFailedError(f"{name} must start with https://.")
    if not partial:
        for name in REQUIRED.get(section, ()):
            if not clean.get(name):
                raise ValidationFailedError(f"{name} is required.")
        if section == "experience" and not (clean.get("title") or clean.get("employer_name")):
            raise ValidationFailedError("Give the job a title or an employer.")
        if section == "education" and not (clean.get("degree") or clean.get("institution")):
            raise ValidationFailedError("Give a degree or an institution.")
    _check_dates(section, clean)
    return clean


def _date(value: Any) -> date:
    if isinstance(value, date):
        return value
    text = str(value)
    try:
        return date.fromisoformat(text + "-01" if len(text) == 7 else text)
    except ValueError:
        raise ValidationFailedError("Dates are YYYY-MM-DD or YYYY-MM.") from None


def _check_dates(section: str, row: dict[str, Any]) -> None:
    def d(value: Any) -> date | None:
        return None if value is None else _date(value)

    if section == "experience":
        start, end = d(row.get("start_month")), d(row.get("end_month"))
        if start and end and end < start:
            raise ValidationFailedError("The end is before the start.")
        if row.get("team_size") is not None and not 0 <= int(row["team_size"]) <= 10000:
            raise ValidationFailedError("team_size must be between 0 and 10000.")
    if section == "education":
        for name in ("start_year", "end_year"):
            y = row.get(name)
            if y is not None and not 1950 <= int(y) <= 2100:
                raise ValidationFailedError(f"{name} must be a year.")
        if row.get("start_year") and row.get("end_year") and row["end_year"] < row["start_year"]:
            raise ValidationFailedError("The end year is before the start year.")
