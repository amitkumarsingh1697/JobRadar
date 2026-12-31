"""Where and how a user searches: locations, search settings, employers (API-PREF-01..08, 10).

These tables are what the per-user matcher filters on (DATA_MODEL §4). The versioned
preferences document (``preference_revision``) keeps weights, alerts and the advanced
settings, and stays what today's scoring reads until the new matching replaces it
(M3.4). ``jobradar db upgrade`` fills these tables from the document once.

Every query names the user (``scope.mine``): the personal edition's connection owns the
tables, so row-level security does not filter it.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.domain.preferences import Preferences
from jobradar.infrastructure.db.models import (
    Company,
    Country,
    PreferenceRevision,
    UserEmployerPreference,
    UserLocationPreference,
    UserSearchPreference,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

MAX_LOCATIONS = 30
ARRANGEMENTS = ("remote", "hybrid", "onsite")
YES_NO = ("yes", "no", "unknown")
REMOTE_MODES = ("remote_only", "remote_preferred", "any", "onsite_preferred")
PERIODS = ("hour", "day", "week", "month", "year")
COMPONENTS = ("base", "total")
EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "internship", "temporary")
SEARCH_FIELDS = ("remote_mode", "excluded_locations", "timezone_window", "salary_floor_amount",
                 "salary_floor_currency", "salary_floor_period", "salary_floor_component",
                 "include_undisclosed_salary", "employment_types", "min_relevance",
                 "freshness_max_days", "salary_target_amount", "salary_flex_pct",
                 "salary_negotiable", "worth_look_pct", "worth_look_min_score")  # fmt: skip
# The v1 preferences keep their own yearly floors (used when JR_MATCH_SOURCE=v1). An
# annual floor in INR or USD is copied there, so one setting drives both engines.
V1_FLOORS = {"INR": "compensation.floor_inr_annual", "USD": "compensation.floor_usd_annual"}
RANGES = {"min_relevance": (0, 100), "freshness_max_days": (1, 365), "worth_look_pct": (0, 50),
          "worth_look_min_score": (0, 100)}  # fmt: skip
LOCATION_FIELDS = ("country_code", "city", "priority", "enabled", "arrangements",
                   "willing_to_relocate", "needs_sponsorship", "work_authorized")  # fmt: skip


@dataclass(frozen=True, slots=True)
class BackfillResult:
    locations: int
    search: bool
    employers: int


class SearchPreferenceService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        personal: bool,
        on_change: Callable[[Session], None] | None = None,
        mirror_floor: Callable[[Actor, str, str], Any] | None = None,
    ) -> None:
        self._sessions = sessions
        self._mirror_floor = mirror_floor  # PreferenceService.set_value, for the v1 floor
        self._personal = personal  # the employer registry's statuses are the owner's own
        self._on_change = on_change  # queues a rescore in the same transaction (M3.4c)

    # ------------------------------------------------------------------- reads

    def all(self) -> dict[str, Any]:
        with self._sessions() as session, session.begin():
            return {
                "locations": self._locations(session),
                "search": self._search(session),
                "employers": self._employers(session),
            }

    def countries(self) -> list[dict[str, Any]]:
        """Supported countries with their default priority (API-PREF-10)."""
        with self._sessions() as session, session.begin():
            rows = session.scalars(
                select(Country).where(Country.is_supported).order_by(Country.name)
            ).all()
            return [{"code": c.code, "name": c.name, "default_priority": c.default_priority,
                     "regions": list(c.region_codes), "currency": c.currency}
                    for c in rows]  # fmt: skip

    # --------------------------------------------------------------- locations

    def put_locations(self, actor: Actor, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Replace the whole list (API-PREF-02)."""
        if len(items) > MAX_LOCATIONS:
            raise ValidationFailedError(f"At most {MAX_LOCATIONS} locations.")
        clean = [_location(i) for i in items]
        keys = [(c["country_code"], (c["city"] or "").casefold()) for c in clean]
        if len(set(keys)) != len(keys):
            raise ValidationFailedError("Each country and city may appear once.")
        with transaction(self._sessions) as session:
            uid = self._uid(session)
            codes = {c["country_code"] for c in clean}
            known = set(session.scalars(
                select(Country.code).where(Country.code.in_(codes), Country.is_supported)
            ))  # fmt: skip
            if codes - known:
                raise ValidationFailedError(
                    "Unknown or unsupported country: " + ", ".join(sorted(codes - known))
                )
            session.execute(
                delete(UserLocationPreference).where(mine(session, UserLocationPreference.user_id))
            )
            for c in clean:
                session.add(UserLocationPreference(user_id=uid, **c))
            session.flush()
            self._changed(session)
            audit.record(session, actor, "preferences.locations", "user", str(uid),
                         count=len(clean))  # fmt: skip
            return self._locations(session)

    # ------------------------------------------------------------------ search

    def patch_search(self, actor: Actor, changes: dict[str, Any]) -> dict[str, Any]:
        """Change some search settings (API-PREF-03)."""
        unknown = set(changes) - set(SEARCH_FIELDS)
        if unknown:
            raise ValidationFailedError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        clean = _search(changes)
        with transaction(self._sessions) as session:
            uid = self._uid(session)
            row = session.scalar(
                select(UserSearchPreference).where(mine(session, UserSearchPreference.user_id))
            )
            if row is None:
                row = UserSearchPreference(user_id=uid)
                session.add(row)
                session.flush()
                session.refresh(row)
            for k, v in clean.items():
                setattr(row, k, v)
            floor = (row.salary_floor_amount, row.salary_floor_currency, row.salary_floor_period)
            if any(x is None for x in floor) and any(x is not None for x in floor):
                raise ValidationFailedError(
                    "A salary floor needs an amount, a currency and a period (or none of them)."
                )
            if row.salary_target_amount is not None:
                if row.salary_floor_amount is None:
                    raise ValidationFailedError("Set a minimum salary before a preferred one.")
                if row.salary_target_amount < row.salary_floor_amount:
                    raise ValidationFailedError(
                        "The preferred salary can't be below the minimum salary."
                    )
            session.flush()
            self._changed(session)
            audit.record(session, actor, "preferences.search", "user", str(uid),
                         fields=sorted(clean))  # fmt: skip
            out = {f: _plain(getattr(row, f)) for f in SEARCH_FIELDS}
        if self._mirror_floor is not None and {"salary_floor_amount", "salary_floor_currency",
                                               "salary_floor_period"} & set(clean):  # fmt: skip
            path = V1_FLOORS.get(out["salary_floor_currency"] or "")
            if path and out["salary_floor_period"] == "year" and out["salary_floor_amount"]:
                self._mirror_floor(actor, path, str(out["salary_floor_amount"]))
        return out

    # --------------------------------------------------------------- employers

    def set_employer(
        self, actor: Actor, employer_id: str, preference: str, reason: str | None = None
    ) -> dict[str, Any]:
        if preference not in ("follow", "exclude"):
            raise ValidationFailedError("Preference is follow or exclude.")
        reason = " ".join((reason or "").split())[:200] or None
        eid = _uuid(employer_id)
        with transaction(self._sessions) as session:
            uid = self._uid(session)
            employer = session.get(Company, eid)
            if employer is None:
                raise NotFoundError("No such employer.")
            row = session.scalar(
                select(UserEmployerPreference).where(
                    mine(session, UserEmployerPreference.user_id),
                    UserEmployerPreference.employer_id == eid,
                )
            )
            if row is None:
                row = UserEmployerPreference(user_id=uid, employer_id=eid, preference=preference)
                session.add(row)
            row.preference, row.reason = preference, reason
            session.flush()
            self._changed(session)
            audit.record(session, actor, f"preferences.employer_{preference}", "employer",
                         str(eid))  # fmt: skip
            return {"employer_id": str(eid), "name": employer.name, "preference": preference,
                    "reason": reason}  # fmt: skip

    def employer_id_for(self, name_or_id: str) -> str:
        """An employer's id from its id or its exact name (case ignored), for the CLI."""
        try:
            return str(uuid.UUID(name_or_id))
        except ValueError:
            pass
        with self._sessions() as session, session.begin():
            ids = session.scalars(
                select(Company.id).where(Company.name.ilike(name_or_id.replace("%", r"\%")))
            ).all()
        if len(ids) != 1:
            raise NotFoundError(
                "No such employer." if not ids else "Several employers have that name; use the id."
            )
        return str(ids[0])

    def clear_employer(self, actor: Actor, employer_id: str) -> None:
        eid = _uuid(employer_id)
        with transaction(self._sessions) as session:
            session.execute(
                delete(UserEmployerPreference).where(
                    mine(session, UserEmployerPreference.user_id),
                    UserEmployerPreference.employer_id == eid,
                )
            )
            self._changed(session)
            audit.record(session, actor, "preferences.employer_cleared", "employer", str(eid))

    # ---------------------------------------------------------------- backfill

    def backfill_from_preferences(self) -> BackfillResult:
        """Fill the tables once from the preferences document (upgrade to 0018c).

        Runs only while the user has no search settings, so ``db upgrade`` can call it
        every time. India comes first with the document's city tiers (Noida and Gurugram
        priority 1, the rest of NCR priority 2); the INR floor becomes the salary floor;
        the exclusion age becomes the maximum job age. In the personal edition, blocked
        employers become excluded and priority employers followed.
        """
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if uid is None:
                return BackfillResult(0, False, 0)
            if session.scalar(
                select(UserSearchPreference.user_id).where(
                    mine(session, UserSearchPreference.user_id)
                )
            ):
                return BackfillResult(0, False, 0)
            body = session.scalar(
                select(PreferenceRevision.body).where(
                    mine(session, PreferenceRevision.user_id), PreferenceRevision.is_current
                )
            )
            prefs = Preferences.model_validate(body) if body else Preferences()
            session.add(UserSearchPreference(
                user_id=uid, remote_mode="any",
                salary_floor_amount=Decimal(str(prefs.compensation.floor_inr_annual)),
                salary_floor_currency="INR", salary_floor_period="year",
                salary_floor_component="base" if prefs.compensation.prefer_fixed else "total",
                include_undisclosed_salary=True, employment_types=["full_time"],
                min_relevance=50, freshness_max_days=prefs.freshness.exclude_days,
            ))  # fmt: skip
            places = 0
            has_india = session.scalar(select(Country.code).where(Country.code == "IN"))
            if has_india and not session.scalar(
                select(UserLocationPreference.id).where(
                    mine(session, UserLocationPreference.user_id)
                )
            ):
                rows: list[tuple[str | None, int]] = [(None, 1)]
                tiers = prefs.locations
                rows += [(c, 1) for c in tiers.noida[:1] + tiers.gurugram[:1]]
                rows += [(c, 2) for c in tiers.ncr if c not in ("ncr",)]
                seen: set[str] = set()
                for city, priority in rows:
                    name = city.title() if city else None
                    key = (name or "").casefold()
                    if key in seen:
                        continue
                    seen.add(key)
                    session.add(UserLocationPreference(
                        user_id=uid, country_code="IN", city=name, priority=priority,
                        enabled=True, arrangements=list(ARRANGEMENTS),
                    ))  # fmt: skip
                    places += 1
            employers = 0
            if self._personal:
                for eid, status in session.execute(
                    select(Company.id, Company.status).where(
                        Company.status.in_(("blocked", "priority"))
                    )
                ):
                    session.add(UserEmployerPreference(
                        user_id=uid, employer_id=eid,
                        preference="exclude" if status == "blocked" else "follow",
                        reason="From your company list",
                    ))  # fmt: skip
                    employers += 1
            session.flush()
            return BackfillResult(places, True, employers)

    # ---------------------------------------------------------------- helpers

    def _changed(self, session: Session) -> None:
        if self._on_change is not None:
            self._on_change(session)

    def _uid(self, session: Session) -> uuid.UUID:
        uid = scoped_user_id(session)
        if uid is None:
            raise ValidationFailedError("Preferences belong to a user; no user is signed in.")
        return uid

    @staticmethod
    def _locations(session: Session) -> list[dict[str, Any]]:
        rows = session.scalars(
            select(UserLocationPreference)
            .where(mine(session, UserLocationPreference.user_id))
            .order_by(UserLocationPreference.priority, UserLocationPreference.country_code,
                      UserLocationPreference.city.nulls_first())
        ).all()  # fmt: skip
        return [{"id": str(r.id), **{f: _plain(getattr(r, f)) for f in LOCATION_FIELDS}}
                for r in rows]  # fmt: skip

    @staticmethod
    def _search(session: Session) -> dict[str, Any] | None:
        row = session.scalar(
            select(UserSearchPreference).where(mine(session, UserSearchPreference.user_id))
        )
        if row is None:
            return None
        return {f: _plain(getattr(row, f)) for f in SEARCH_FIELDS}

    @staticmethod
    def _employers(session: Session) -> list[dict[str, Any]]:
        rows = session.execute(
            select(UserEmployerPreference, Company.name)
            .join(Company, Company.id == UserEmployerPreference.employer_id)
            .where(mine(session, UserEmployerPreference.user_id))
            .order_by(UserEmployerPreference.preference, Company.name)
        ).all()
        return [{"employer_id": str(p.employer_id), "name": name, "preference": p.preference,
                 "reason": p.reason} for p, name in rows]  # fmt: skip


# -------------------------------------------------------------------- validation


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    return list(value) if isinstance(value, (list, tuple)) else value


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise NotFoundError("No such employer.") from None


def _choice(name: str, value: Any, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ValidationFailedError(f"{name} must be one of: {', '.join(allowed)}.")
    return str(value)


def _subset(name: str, value: Any, allowed: tuple[str, ...]) -> list[str]:
    if not isinstance(value, list) or not value or not set(value) <= set(allowed):
        raise ValidationFailedError(f"{name} must be a non-empty list of: {', '.join(allowed)}.")
    return [a for a in allowed if a in value]


def _bool(name: str, value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValidationFailedError(f"{name} must be true or false.")
    return value


def _location(item: dict[str, Any]) -> dict[str, Any]:
    unknown = set(item) - set(LOCATION_FIELDS)
    if unknown:
        raise ValidationFailedError(f"Unknown fields: {', '.join(sorted(unknown))}.")
    code = str(item.get("country_code") or "").upper()
    if len(code) != 2 or not code.isalpha():
        raise ValidationFailedError("country_code is a two-letter ISO code.")
    city = item.get("city")
    if city is not None:
        if not isinstance(city, str):
            raise ValidationFailedError("city must be text.")
        city = " ".join(city.split())[:120] or None
    priority = item.get("priority", 1)
    if not isinstance(priority, int) or isinstance(priority, bool) or not 1 <= priority <= 3:
        raise ValidationFailedError("priority is 1, 2 or 3.")
    return {
        "country_code": code,
        "city": city,
        "priority": priority,
        "enabled": _bool("enabled", item.get("enabled", True)),
        "arrangements": _subset(
            "arrangements", item.get("arrangements", list(ARRANGEMENTS)), ARRANGEMENTS
        ),
        "willing_to_relocate": _bool("willing_to_relocate", item.get("willing_to_relocate", False)),
        "needs_sponsorship": _choice(
            "needs_sponsorship", item.get("needs_sponsorship", "unknown"), YES_NO
        ),
        "work_authorized": _choice(
            "work_authorized", item.get("work_authorized", "unknown"), YES_NO
        ),
    }


def _search(changes: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in changes.items():
        if name == "remote_mode":
            out[name] = _choice(name, value, REMOTE_MODES)
        elif name == "excluded_locations":
            if not isinstance(value, list) or len(value) > 50:
                raise ValidationFailedError("excluded_locations is a list of up to 50 places.")
            items = [" ".join(str(v).split())[:120] for v in value]
            out[name] = list(dict.fromkeys(i for i in items if i))
        elif name == "timezone_window":
            out[name] = _window(value)
        elif name in ("salary_floor_amount", "salary_target_amount"):
            out[name] = _amount(value, name)
        elif name == "salary_flex_pct":
            if value is not None and (
                not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 50
            ):
                raise ValidationFailedError("salary_flex_pct must be a whole number 0–50.")
            out[name] = value
        elif name == "salary_negotiable":
            out[name] = None if value is None else _bool(name, value)
        elif name == "salary_floor_currency":
            if value is not None and (not isinstance(value, str) or len(value) != 3
                                      or not value.isalpha()):  # fmt: skip
                raise ValidationFailedError("salary_floor_currency is a 3-letter code.")
            out[name] = value.upper() if value else None
        elif name == "salary_floor_period":
            out[name] = None if value is None else _choice(name, value, PERIODS)
        elif name == "salary_floor_component":
            out[name] = _choice(name, value, COMPONENTS)
        elif name == "include_undisclosed_salary":
            out[name] = _bool(name, value)
        elif name == "employment_types":
            out[name] = _subset(name, value, EMPLOYMENT_TYPES)
        elif name in RANGES:
            low, high = RANGES[name]
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise ValidationFailedError(f"{name} must be a whole number {low}–{high}.")
            out[name] = value
    return out


def _amount(value: Any, name: str = "salary_floor_amount") -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValidationFailedError(f"{name} must be a number.")
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        raise ValidationFailedError(f"{name} must be a number.") from None
    if not amount.is_finite() or amount <= 0 or amount >= Decimal("1e12"):
        raise ValidationFailedError(f"{name} must be above 0.")
    return amount.quantize(Decimal("0.01"))


def _window(value: Any) -> dict[str, float] | None:
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"min_offset", "max_offset"}:
        raise ValidationFailedError("timezone_window is {min_offset, max_offset} in hours.")
    lo, hi = value["min_offset"], value["max_offset"]
    for v in (lo, hi):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not -12 <= v <= 14:
            raise ValidationFailedError("Time-zone offsets are between -12 and +14 hours.")
    if lo > hi:
        raise ValidationFailedError("min_offset is above max_offset.")
    return {"min_offset": float(lo), "max_offset": float(hi)}
