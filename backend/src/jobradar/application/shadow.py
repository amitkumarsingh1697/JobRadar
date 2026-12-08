"""Shadow comparison of the v1 and v2 open-job sets (M2.5c, DATABASE_MIGRATIONS §6).

Until the reads move to v2 (M4, KI-13), every job carries both the v1
``verification_state`` and the v2 ``lifecycle_status``. Before Gate 2 the two must
agree on which jobs are open, except where v2 is deliberately stricter or more
careful:

* ``stale`` (no complete board fetch lately) is "open, unconfirmed" in v2: v1 keeps the
  job open, so it counts as agreement;
* ``removed_from_source`` with v1 ``closed`` is the same closure under its v2 name.

Everything else where one says open and the other closed is a disagreement, listed
with up to ``SAMPLE`` job ids per pair so it can be looked at. Each comparison is
appended to ``<data>/shadow/compare.jsonl`` for the week-long watch.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.models import Job

SAMPLE = 5
V1_CLOSED = frozenset({"closed"})
V2_CLOSED = frozenset({"closed", "removed_from_source", "expired", "rejected_invalid"})


@dataclass(slots=True)
class ShadowReport:
    at: datetime
    jobs: int
    both_open: int = 0
    both_closed: int = 0
    open_only_in_v1: int = 0
    open_only_in_v2: int = 0
    pairs: dict[str, int] = field(default_factory=dict)  # "v1 → v2": jobs
    samples: dict[str, list[str]] = field(default_factory=dict)  # disagreements only

    @property
    def disagreements(self) -> int:
        return self.open_only_in_v1 + self.open_only_in_v2

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["at"] = self.at.isoformat()
        data["disagreements"] = self.disagreements
        return data


def _v1_open(state: str) -> bool:
    return state not in V1_CLOSED


def _v2_open(status: str | None) -> bool:
    return status is not None and status not in V2_CLOSED


class ShadowService:
    def __init__(self, sessions: sessionmaker[Session], data_dir: Path) -> None:
        self._sessions = sessions
        self._log = data_dir / "shadow" / "compare.jsonl"

    def compare(self, *, record: bool = False) -> ShadowReport:
        with self._sessions() as session:
            rows = session.execute(
                select(Job.verification_state, Job.lifecycle_status, func.count()).group_by(
                    Job.verification_state, Job.lifecycle_status
                )
            ).all()
            report = ShadowReport(datetime.now(UTC), sum(n for *_, n in rows))
            for v1, v2, n in rows:
                report.pairs[f"{v1} → {v2}"] = n
                one, two = _v1_open(v1), _v2_open(v2)
                if one and two:
                    report.both_open += n
                elif not one and not two:
                    report.both_closed += n
                else:
                    if one:
                        report.open_only_in_v1 += n
                    else:
                        report.open_only_in_v2 += n
                    ids = session.scalars(
                        select(Job.id)
                        .where(Job.verification_state == v1, Job.lifecycle_status == v2)
                        .order_by(Job.first_seen_at.desc())
                        .limit(SAMPLE)
                    )
                    report.samples[f"{v1} → {v2}"] = [str(i) for i in ids]
        if record:
            self._log.parent.mkdir(parents=True, exist_ok=True)
            with self._log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(report.to_json(), ensure_ascii=False) + "\n")
        return report

    def history(self, limit: int = 14) -> list[dict[str, Any]]:
        if not self._log.exists():
            return []
        lines = self._log.read_text(encoding="utf-8").splitlines()[-limit:]
        return [json.loads(line) for line in lines if line.strip()]
