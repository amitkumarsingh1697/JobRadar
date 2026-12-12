"""A user's role families: suggest, approve, reject, add, prioritise (API-ROLE-01..06).

* :meth:`RoleService.suggest` scores every family against the profile (usable skills:
  verified, or read from a resume with confidence ≥ 0.7) and writes the top ones as
  ``suggested``. Approved and rejected families keep their state and only get the new
  score and reasons; a suggestion that no longer qualifies is withdrawn.
* Changing a family records ``decided_at`` and is audited. Seniority ranges are checked
  against CANONICAL §10; custom and excluded titles are short, de-duplicated lists.
* :meth:`RoleService.strategies` shows, for each approved family, which titles, skills
  and exclusions define a candidate job for this user (ROLE_TAXONOMY §6).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.domain import career, roles
from jobradar.domain import taxonomy as tax
from jobradar.domain.preferences import Preferences
from jobradar.infrastructure.db.models import (
    CandidateExperience,
    CandidateProfile,
    CandidateRole,
    CandidateSkill,
    PreferenceRevision,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

MAX_TITLES = 20
TITLE_MAX = 120
STATES = ("suggested", "approved", "rejected")
# The v1 preference families (title keyword groups) and the taxonomy families they meant.
V1_FAMILIES: dict[str, tuple[str, ...]] = {
    "java_lead": ("java_backend", "tech_lead"),
    "java_senior": ("java_backend",),
    "full_stack": ("full_stack",),
    "tech_lead": ("tech_lead",),
    "staff": ("staff_principal",),
    "manager": ("engineering_manager",),
    "ai": ("ai_engineering", "llm_engineering"),
}


class RoleService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        taxonomy: Callable[[], tax.Taxonomy] = tax.load,
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        on_change: Callable[[Session], None] | None = None,
    ) -> None:
        self._sessions = sessions
        self._taxonomy = taxonomy
        self._today = today
        self._on_change = on_change  # queues a rescore in the same transaction (M3.4c)

    # --------------------------------------------------------------- catalogue

    def families(self) -> list[dict[str, Any]]:
        """The taxonomy to browse (API-ROLE-01)."""
        t = self._taxonomy()
        names = dict(t.categories)
        return [
            {
                "slug": f.slug, "name": f.name, "category": f.category,
                "category_name": names.get(f.category, f.category), "parent": f.parent,
                "leadership_expected": f.leadership,
                "titles": [x.title for x in f.titles if x.kind == "canonical"],
            }
            for f in t.families.values()
        ]  # fmt: skip

    # ------------------------------------------------------------------- reads

    def list_roles(self) -> list[dict[str, Any]]:
        with self._sessions() as session, session.begin():
            return [self._view(r) for r in self._rows(session)]

    # ---------------------------------------------------------------- suggest

    def suggest(self, actor: Actor) -> list[dict[str, Any]]:
        """Re-run inference from the current profile (API-ROLE-03)."""
        t = self._taxonomy()
        with transaction(self._sessions) as session:
            uid = self._uid(session)
            found = {s.family: s for s in roles.suggest(self._candidate(session, t), t)}
            rows = {r.role_family_id: r for r in self._rows(session)}
            for slug, s in found.items():
                fid = t.families[slug].id
                row = rows.get(fid)
                if row is None:
                    row = CandidateRole(user_id=uid, role_family_id=fid, state="suggested",
                                        seniority_min=s.seniority_min,
                                        seniority_max=s.seniority_max)  # fmt: skip
                    session.add(row)
                    rows[fid] = row
                row.suggestion_score = Decimal(str(s.score))
                row.suggestion_reasons = _reasons(s)
            for fid, row in list(rows.items()):
                if row.state == "suggested" and _slug(t, fid) not in found:
                    session.delete(row)  # no longer qualifies
                    rows.pop(fid)
            session.flush()
            audit.record(session, actor, "role_family.suggested", "candidate_profile", None,
                         families=sorted(found))  # fmt: skip
            return [self._view(r) for r in self._rows(session)]

    # ---------------------------------------------------------------- changes

    def add(self, actor: Actor, family: str) -> dict[str, Any]:
        """Add a family by hand; it is approved at once (API-ROLE-04)."""
        t = self._taxonomy()
        f = t.families.get(family)
        if f is None:
            raise NotFoundError(f"No role family {family!r}.")
        with transaction(self._sessions) as session:
            uid = self._uid(session)
            row = session.scalar(
                select(CandidateRole).where(
                    mine(session, CandidateRole.user_id), CandidateRole.role_family_id == f.id
                )
            )
            if row is not None and row.state == "approved":
                raise ConflictError(f"{f.name} is already one of your role families.")
            if row is None:
                row = CandidateRole(user_id=uid, role_family_id=f.id)
                session.add(row)
            row.state, row.decided_at = "approved", datetime.now(UTC)
            session.flush()
            audit.record(session, actor, "role_family.approved", "role_family", f.slug)
            self._changed(session)
            return self._view(row)

    def update(
        self,
        actor: Actor,
        candidate_role_id: str,
        *,
        state: str | None = None,
        priority: int | None = None,
        seniority_min: str | None = None,
        seniority_max: str | None = None,
        custom_titles: list[str] | None = None,
        excluded_titles: list[str] | None = None,
        clear: frozenset[str] = frozenset(),
    ) -> dict[str, Any]:
        """Approve or reject, set priority, seniority range and titles (API-ROLE-05).

        ``clear`` names fields to set back to empty (priority, seniority_min/max).
        """
        if state is not None and state not in STATES:
            raise ValidationFailedError("State is suggested, approved or rejected.")
        if priority is not None and not 1 <= priority <= 20:
            raise ValidationFailedError("Priority is 1 (first) to 20.")
        for level in (seniority_min, seniority_max):
            if level is not None and level not in roles.LEVELS:
                raise ValidationFailedError(f"Unknown seniority level {level!r}.")
        with transaction(self._sessions) as session:
            row = session.scalar(
                select(CandidateRole).where(
                    mine(session, CandidateRole.user_id),
                    CandidateRole.id == _uuid(candidate_role_id),
                )
            )
            if row is None:
                raise NotFoundError("Not one of your role families.")
            if state is not None and state != row.state:
                row.state, row.decided_at = state, datetime.now(UTC)
                audit.record(session, actor, f"role_family.{state}", "candidate_role",
                             str(row.id))  # fmt: skip
            if priority is not None or "priority" in clear:
                row.priority = priority
            if seniority_min is not None or "seniority_min" in clear:
                row.seniority_min = seniority_min
            if seniority_max is not None or "seniority_max" in clear:
                row.seniority_max = seniority_max
            if row.seniority_min and row.seniority_max:
                lo, hi = roles.LEVELS.index(row.seniority_min), roles.LEVELS.index(
                    row.seniority_max)  # fmt: skip
                if lo > hi:
                    raise ValidationFailedError("The lowest seniority is above the highest.")
            if custom_titles is not None:
                row.custom_titles = _titles(custom_titles)
            if excluded_titles is not None:
                row.excluded_titles = _titles(excluded_titles)
            session.flush()
            self._changed(session)
            return self._view(row)

    # --------------------------------------------------------------- strategy

    def strategies(self) -> list[dict[str, Any]]:
        """The search strategy of each approved family (API-ROLE-06)."""
        t = self._taxonomy()
        with self._sessions() as session, session.begin():
            rows = self._rows(session)
            skills = session.execute(
                select(CandidateSkill.skill_id, CandidateSkill.tier, CandidateSkill.provenance,
                       CandidateSkill.confidence)
                .where(mine(session, CandidateSkill.user_id),
                       CandidateSkill.removed_by_user.is_(False),
                       CandidateSkill.skill_id.is_not(None))
            ).all()  # fmt: skip
        usable = _usable(t, skills)
        primary = frozenset(s for s, tier in usable.items() if tier == "primary")
        rejected = [_slug(t, r.role_family_id) for r in rows if r.state == "rejected"]
        out = []
        for r in sorted((r for r in rows if r.state == "approved"),
                        key=lambda r: (r.priority or 99, _slug(t, r.role_family_id))):  # fmt: skip
            slug = _slug(t, r.role_family_id)
            if slug not in t.families:
                continue
            s = roles.strategy(
                slug, primary_skills=primary, skills=frozenset(usable),
                seniority_min=r.seniority_min, seniority_max=r.seniority_max,
                custom_titles=list(r.custom_titles), excluded_titles=list(r.excluded_titles),
                rejected_families=[x for x in rejected if x], t=t,
            )  # fmt: skip
            out.append({"candidate_role_id": str(r.id), "role_family": slug,
                        "name": t.families[slug].name, **_asdict(s)})  # fmt: skip
        return out

    # ---------------------------------------------------------------- helpers

    def backfill_from_preferences(self) -> int:
        """Personal edition upgrade: the v1 role targets become approved role families.

        Runs once (only while the owner has no role families), so ``db upgrade`` can call
        it every time. Order follows the document; unknown keys are skipped. Returns the
        number of families written.
        """
        t = self._taxonomy()
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if uid is None or self._rows(session):
                return 0
            body = session.scalar(
                select(PreferenceRevision.body).where(
                    mine(session, PreferenceRevision.user_id), PreferenceRevision.is_current
                )
            )
            prefs = Preferences.model_validate(body) if body else Preferences()
            slugs = [s for key in prefs.roles.families for s in V1_FAMILIES.get(key, ())]
            wanted = [s for s in dict.fromkeys(slugs) if s in t.families]
            for priority, slug in enumerate(wanted, start=1):
                session.add(CandidateRole(
                    user_id=uid, role_family_id=t.families[slug].id, state="approved",
                    priority=priority, decided_at=datetime.now(UTC),
                    suggestion_reasons=[{"kind": "preferences", "text": "From your role targets"}],
                ))  # fmt: skip
            session.flush()
            return len(wanted)

    def _changed(self, session: Session) -> None:
        if self._on_change is not None:
            self._on_change(session)

    def _uid(self, session: Session) -> uuid.UUID:
        uid = scoped_user_id(session)
        if uid is None:
            raise ValidationFailedError("Role families belong to a user; no user is signed in.")
        return uid

    @staticmethod
    def _rows(session: Session) -> list[CandidateRole]:
        return list(session.scalars(
            select(CandidateRole)
            .where(mine(session, CandidateRole.user_id))
            .order_by(CandidateRole.priority.nulls_last(),
                      CandidateRole.suggestion_score.desc().nulls_last())
        ).all())  # fmt: skip

    def _candidate(self, session: Session, t: tax.Taxonomy) -> roles.Candidate:
        skills = session.execute(
            select(CandidateSkill.skill_id, CandidateSkill.tier, CandidateSkill.provenance,
                   CandidateSkill.confidence)
            .where(mine(session, CandidateSkill.user_id),
                   CandidateSkill.removed_by_user.is_(False),
                   CandidateSkill.skill_id.is_not(None))
        ).all()  # fmt: skip
        usable = _usable(t, skills)
        jobs = session.execute(
            select(CandidateExperience.title, CandidateExperience.start_month,
                   CandidateExperience.end_month, CandidateExperience.is_current,
                   CandidateExperience.provenance, CandidateExperience.confidence)
            .where(mine(session, CandidateExperience.user_id),
                   CandidateExperience.removed_by_user.is_(False),
                   CandidateExperience.is_internship.is_(False))
        ).all()  # fmt: skip
        prof = session.scalar(
            select(CandidateProfile).where(mine(session, CandidateProfile.user_id))
        )
        return roles.Candidate(
            skills=frozenset(usable),
            primary=frozenset(s for s, tier in usable.items() if tier == "primary"),
            jobs=tuple(
                roles.Job(title or "", start, end, bool(cur))
                for title, start, end, cur, p, c in jobs
                if title and career.usable(p, float(c) if c is not None else None)
            ),
            leadership=prof.leadership_level if prof else None,
            seniority=prof.seniority_level if prof else None,
            today=self._today(),
        )

    def _view(self, row: CandidateRole) -> dict[str, Any]:
        t = self._taxonomy()
        slug = _slug(t, row.role_family_id)
        f = t.families.get(slug or "")
        reasons = [r for r in row.suggestion_reasons or [] if r.get("kind") != "caution"]
        cautions = [r["text"] for r in row.suggestion_reasons or [] if r.get("kind") == "caution"]
        return {
            "id": str(row.id),
            "role_family": {
                "id": str(row.role_family_id),
                "slug": slug,
                "name": f.name if f else slug,
            },
            "state": row.state,
            "suggestion_score": _float(row.suggestion_score),
            "priority": row.priority,
            "seniority_min": row.seniority_min,
            "seniority_max": row.seniority_max,
            "custom_titles": list(row.custom_titles or []),
            "excluded_titles": list(row.excluded_titles or []),
            "reasons": reasons,
            "cautions": cautions,
            "decided_at": row.decided_at,
        }


def _float(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _usable(t: tax.Taxonomy, rows: Any) -> dict[str, str]:
    """Skill slug -> tier, for skills matching may use (CANONICAL §11)."""
    by_id = {s.id: s.slug for s in t.skills.values()}
    return {
        by_id[i]: tier
        for i, tier, p, c in rows
        if i in by_id and career.usable(p, float(c) if c is not None else None)
    }


def _slug(t: tax.Taxonomy, family_id: uuid.UUID) -> str:
    for f in t.families.values():
        if f.id == family_id:
            return f.slug
    return ""


def _reasons(s: roles.Suggestion) -> list[dict[str, Any]]:
    return [*s.reasons, *({"kind": "caution", "text": c} for c in s.cautions)]


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise NotFoundError("Not one of your role families.") from None


def _titles(values: list[str]) -> list[str]:
    out: list[str] = []
    for v in values:
        text = " ".join(str(v).split())
        if not text:
            continue
        if len(text) > TITLE_MAX:
            raise ValidationFailedError(f"A title is longer than {TITLE_MAX} characters.")
        if text.casefold() not in {o.casefold() for o in out}:
            out.append(text)
    if len(out) > MAX_TITLES:
        raise ValidationFailedError(f"At most {MAX_TITLES} titles.")
    return out


def _asdict(s: roles.Strategy) -> dict[str, Any]:
    return {k: getattr(s, k) for k in roles.Strategy.__slots__ if k != "family"}
