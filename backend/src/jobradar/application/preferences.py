"""Owner preferences as versioned revisions (ADR-012). YAML is only import/export.

Every change creates a new revision; the previous one is kept for history and so that
scores can say which revision produced them. Personal values never live in code.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import yaml
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ValidationFailedError
from jobradar.domain.preferences import Preferences
from jobradar.infrastructure.db.models import PreferenceRevision
from jobradar.infrastructure.db.session import transaction

MAX_YAML_BYTES = 64 * 1024
# Paths whose values are personal and must never appear in audit details or messages.
PRIVATE_PREFIXES = ("compensation", "profile")


@dataclass(frozen=True, slots=True)
class PreferencesView:
    revision: int  # 0 = built-in defaults, nothing stored yet
    prefs: Preferences
    created_at: datetime | None
    created_by: str | None
    note: str | None


ChangeHook = Callable[[Actor], object]


class PreferenceService:
    """``on_change`` runs after every stored change (the composition root passes the
    re-evaluation of open jobs, so scores always reflect the current revision)."""

    def __init__(
        self, sessions: sessionmaker[Session], on_change: ChangeHook | None = None
    ) -> None:
        self._sessions = sessions
        self._on_change = on_change

    def _changed(self, actor: Actor, view: PreferencesView) -> PreferencesView:
        if self._on_change is not None:
            self._on_change(actor)
        return view

    # ------------------------------------------------------------------ reads

    def current(self) -> PreferencesView:
        with self._sessions() as session:
            return _current(session)

    def history(self, limit: int = 20) -> list[PreferencesView]:
        limit = max(1, min(limit, 200))
        with self._sessions() as session:
            rows = session.scalars(
                select(PreferenceRevision).order_by(PreferenceRevision.revision.desc()).limit(limit)
            )
            return [_view(r) for r in rows]

    def export_yaml(self) -> str:
        """The full current preferences. Contains personal values: never log or commit it."""
        body = self.current().prefs.model_dump(mode="json")
        return yaml.safe_dump(body, sort_keys=False, allow_unicode=True)

    # ----------------------------------------------------------------- writes

    def replace(self, actor: Actor, prefs: Preferences, note: str | None = None) -> PreferencesView:
        with transaction(self._sessions) as session:
            view = _store(session, actor, prefs, note, changed=["(full replace)"])
        return self._changed(actor, view)

    def import_yaml(self, actor: Actor, text: str, *, merge: bool = True) -> PreferencesView:
        """Validate and store a YAML document.

        ``merge=True`` (default) applies the file on top of the current revision, so a
        private file holding only ``compensation`` and ``profile`` keeps everything else.
        """
        if len(text.encode()) > MAX_YAML_BYTES:
            raise ValidationFailedError(f"preferences file is larger than {MAX_YAML_BYTES} bytes")
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            where = f" at line {mark.line + 1}" if mark is not None else ""
            raise ValidationFailedError(f"not valid YAML{where}") from exc
        if data is None:
            data = {}
        if not isinstance(data, dict):
            raise ValidationFailedError("preferences YAML must be a mapping at the top level")
        with transaction(self._sessions) as session:
            base = _current(session).prefs.model_dump(mode="json") if merge else {}
            merged = _deep_merge(base, data)
            prefs = _validate(merged)
            view = _store(session, actor, prefs, "imported from YAML", changed=_paths(data))
        return self._changed(actor, view)

    def set_value(self, actor: Actor, path: str, raw_value: str) -> PreferencesView:
        """Set one dotted path, e.g. ``freshness.flag_days`` = ``21``. The value is YAML."""
        keys = [k for k in path.strip().split(".") if k]
        if not keys or any(not k.replace("_", "").isalnum() for k in keys):
            raise ValidationFailedError("path must look like section.field")
        try:
            value = yaml.safe_load(raw_value)
        except yaml.YAMLError as exc:
            raise ValidationFailedError("value is not valid YAML") from exc
        with transaction(self._sessions) as session:
            body = _current(session).prefs.model_dump(mode="json")
            node: Any = body
            for k in keys[:-1]:
                if not isinstance(node, dict) or k not in node:
                    raise ValidationFailedError(f"unknown preference path: {path}")
                node = node[k]
            if not isinstance(node, dict) or (
                keys[-1] not in node and not _is_open_mapping(keys[:-1])
            ):
                raise ValidationFailedError(f"unknown preference path: {path}")
            node[keys[-1]] = value
            prefs = _validate(body)
            view = _store(session, actor, prefs, f"set {path}", changed=[path])
        return self._changed(actor, view)


# ---------------------------------------------------------------------- helpers

# Mappings whose keys are user-defined (new keys are allowed by set_value).
_OPEN_MAPPINGS = {
    ("roles", "families"),
    ("roles", "excluded_families"),
    ("compensation", "fx"),
}


def _is_open_mapping(parent: list[str]) -> bool:
    return tuple(parent) in _OPEN_MAPPINGS


def _current(session: Session) -> PreferencesView:
    row = session.scalar(select(PreferenceRevision).where(PreferenceRevision.is_current.is_(True)))
    if row is None:
        return PreferencesView(0, Preferences(), None, None, "built-in defaults")
    return _view(row)


def _view(row: PreferenceRevision) -> PreferencesView:
    return PreferencesView(
        row.revision, Preferences.model_validate(row.body), row.created_at, row.created_by, row.note
    )


def _validate(body: dict[str, Any]) -> Preferences:
    try:
        return Preferences.model_validate(body)
    except ValidationError as exc:
        problems = []
        for err in exc.errors()[:10]:
            loc = ".".join(str(p) for p in err["loc"])
            problems.append(f"{loc}: {err['msg']}")
        # Messages name fields and rules only, never the submitted values.
        raise ValidationFailedError("invalid preferences: " + "; ".join(problems)) from exc


def _store(
    session: Session, actor: Actor, prefs: Preferences, note: str | None, *, changed: list[str]
) -> PreferencesView:
    # Serialize writers: lock the current row (if any) before computing the next number.
    session.execute(
        select(PreferenceRevision.id)
        .where(PreferenceRevision.is_current.is_(True))
        .with_for_update()
    )
    last = session.scalar(select(func.max(PreferenceRevision.revision))) or 0
    session.execute(
        update(PreferenceRevision)
        .where(PreferenceRevision.is_current.is_(True))
        .values(is_current=False)
    )
    row = PreferenceRevision(
        revision=last + 1,
        created_by=actor.kind.value,
        body=prefs.model_dump(mode="json"),
        is_current=True,
        note=(note or "")[:500] or None,
    )
    session.add(row)
    session.flush()
    audit.record(
        session,
        actor,
        "preferences.updated",
        "preference_revision",
        str(row.revision),
        # Only the paths, and private sections are named but never valued.
        changed=sorted(set(changed))[:50],
    )
    return _view(row)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def _paths(data: dict[str, Any], prefix: str = "") -> list[str]:
    paths: list[str] = []
    for key, value in data.items():
        p = f"{prefix}{key}"
        if isinstance(value, dict) and value and not p.startswith(PRIVATE_PREFIXES):
            paths.extend(_paths(value, p + "."))
        else:
            paths.append(str(p))
    return paths
