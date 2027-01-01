"""`jobradar db verify-v2`: checks that a database upgraded to the v2 schema lost nothing.

Runs the data validation checklist of DATABASE_MIGRATIONS §6 for the revisions that
exist so far (0011–0016b). Checks for later revisions report "not yet applicable" until
their migrations land. Read-only: it never changes data.

Row conservation compares today's counts with the manifest of the backup taken before
the upgrade (``db upgrade`` insists on one). The server may have kept collecting since,
so counts may grow; a smaller count is a failure.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.domain.matching import SCORING_VERSION
from jobradar.domain.preferences import SCORING_VERSION as V1_SCORING_VERSION
from jobradar.infrastructure.db.models import USER_OWNED, OwnerAccount, UserIdentity

# Table names before ADR-V2-019 (0014) → after; backup manifests may use either.
RENAMED = {"company": "employer"}

PASS, FAIL, NOT_YET = "pass", "fail", "not yet applicable"


@dataclass(frozen=True, slots=True)
class UpgradeCheck:
    name: str
    result: str
    detail: str


class UpgradeChecks:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        expected_head: Callable[[], str | None],
        baseline: Callable[[], tuple[str, dict[str, int]] | None],
    ) -> None:
        """``baseline`` gives the newest pre-upgrade backup's name and table counts."""
        self._sessions = sessions
        self._head = expected_head
        self._baseline = baseline

    def run(self) -> list[UpgradeCheck]:
        with self._sessions() as session:
            conn = session.connection()
            checks = [
                self._schema(conn),
                self._rows(conn),
                self._ownership(conn),
                self._telegram(conn),
                self._sign_in(session),
                self._sources(conn),
                self._applications(conn),
                self._matches(conn),
                self._lifecycle(conn),
                self._compensation(conn),
                self._locations(conn),
                self._roles(conn),
                self._career(conn),
                self._search_prefs(conn),
                self._scoring(conn),
            ]
        return checks

    # ------------------------------------------------------------------ checks

    def _sources(self, conn: Connection) -> UpgradeCheck:
        """0015: every provider has a permission and a review record; every board that
        was collected before (verified) is still collectable (active), unless its current
        status was set by hand (Operations, Sources), which the audit log shows."""
        has = conn.execute(
            text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'employer_source' AND column_name = 'status'"
            )
        ).first()
        if has is None:
            return UpgradeCheck("Sources", NOT_YET, "arrives with migration 0015")
        unreviewed = conn.scalar(
            text(
                "SELECT count(*) FROM source_provider p WHERE NOT EXISTS ("
                "SELECT 1 FROM source_permission_review r WHERE r.provider_key = p.key)"
            )
        )
        drifted = conn.scalar(
            text(
                "SELECT count(*) FROM employer_source es WHERE "
                "(verification_status = 'verified') <> "
                "(status IN ('approved','active','degraded')) "
                "AND NOT EXISTS (SELECT 1 FROM audit_event a "
                "WHERE a.target_type = 'employer_source' AND a.target_id = es.id::text "
                "AND a.action = 'source.updated' "
                "AND a.details #>> '{after,status}' = es.status)"
            )
        )
        if unreviewed or drifted:
            return UpgradeCheck(
                "Sources",
                FAIL,
                f"{unreviewed} providers without a review, {drifted} boards whose "
                "collectability changed",
            )
        boards = conn.scalar(text("SELECT count(*) FROM employer_source WHERE status = 'active'"))
        return UpgradeCheck(
            "Sources", PASS, f"every provider reviewed; {boards} collected boards unchanged"
        )

    def _applications(self, conn: Connection) -> UpgradeCheck:
        """0016a: applications are keyed per user; every one has an owner and history."""
        has = conn.execute(
            text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_name = 'application' AND column_name = 'id'"
            )
        ).first()
        if has is None:
            return UpgradeCheck("Applications", NOT_YET, "arrives with migration 0016a")
        total, unowned, doubled = conn.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE user_id IS NULL), "
                "count(*) - count(DISTINCT (user_id, job_id)) FROM application"
            )
        ).one()
        silent = conn.scalar(
            text(
                "SELECT count(*) FROM application a WHERE NOT EXISTS (SELECT 1 FROM "
                "application_event e WHERE e.job_id = a.job_id AND e.user_id = a.user_id)"
            )
        )
        if unowned or doubled:
            return UpgradeCheck(
                "Applications",
                FAIL,
                f"{unowned} without an owner, {doubled} duplicated for one user and job",
            )
        note = f"; {silent} without a history" if silent else ""
        return UpgradeCheck("Applications", PASS, f"{total} kept, one per user and job{note}")

    def _has_lifecycle(self, conn: Connection) -> bool:
        return (
            conn.execute(
                text(
                    "SELECT 1 FROM information_schema.columns "
                    "WHERE table_name = 'job' AND column_name = 'lifecycle_status'"
                )
            ).first()
            is not None
        )

    def _matches(self, conn: Connection) -> UpgradeCheck:
        """0016b: the owner has a match for every evaluated job (self-hosted), and every
        match the v1 evaluation wrote mirrors the job's v1 eligibility. Matches written by
        the new matching (M3.4d, ``JR_MATCH_SOURCE=new``) carry its own scoring version and
        its own eligibility, so they are not compared with v1."""
        if not self._has_lifecycle(conn):
            return UpgradeCheck("Job and match", NOT_YET, "arrives with migration 0016b")
        owner = conn.scalar(
            text("SELECT id FROM app_user WHERE role = 'admin' ORDER BY created_at LIMIT 1")
        )
        missing = conn.scalar(
            text(
                "SELECT count(*) FROM job j WHERE j.eligibility <> 'unevaluated' AND NOT EXISTS "
                "(SELECT 1 FROM job_match m WHERE m.job_id = j.id AND m.user_id = :owner)"
            ),
            {"owner": owner},
        )
        drifted = conn.scalar(
            text(
                "SELECT count(*) FROM job j JOIN job_match m ON m.job_id = j.id "
                "AND m.user_id = :owner WHERE m.scoring_version = :v1 AND m.eligibility <> "
                "CASE j.eligibility WHEN 'eligible' THEN 'eligible' "
                "WHEN 'rejected' THEN 'ineligible' ELSE 'unknown' END"
            ),
            {"owner": owner, "v1": V1_SCORING_VERSION},
        )
        if owner is None or missing or drifted:
            return UpgradeCheck(
                "Job and match",
                FAIL,
                f"{missing} jobs without the owner's match, {drifted} matches out of step",
            )
        jobs = conn.scalar(text("SELECT count(*) FROM job"))
        return UpgradeCheck(
            "Job and match", PASS, f"{jobs} jobs; every evaluated one has the owner's match"
        )

    def _lifecycle(self, conn: Connection) -> UpgradeCheck:
        """0016b: every job has a lifecycle, and none closed that v1 did not close."""
        if not self._has_lifecycle(conn):
            return UpgradeCheck("Lifecycle", NOT_YET, "arrives with migration 0016b")
        missing, wrongly_closed = conn.execute(
            text(
                "SELECT count(*) FILTER (WHERE lifecycle_status IS NULL), "
                "count(*) FILTER (WHERE lifecycle_status = 'closed' "
                "AND verification_state <> 'closed') FROM job"
            )
        ).one()
        if missing or wrongly_closed:
            return UpgradeCheck(
                "Lifecycle",
                FAIL,
                f"{missing} jobs without a lifecycle, {wrongly_closed} closed but open in v1",
            )
        return UpgradeCheck("Lifecycle", PASS, "every job has a lifecycle; no job newly closed")

    def _compensation(self, conn: Connection) -> UpgradeCheck:
        """0017a: every job's pay was read, and every disclosed v1 salary kept its amounts."""
        has = conn.scalar(text("SELECT to_regclass('job_compensation') IS NOT NULL"))
        if not has:
            return UpgradeCheck("Compensation", NOT_YET, "arrives with migration 0017a")
        unread, lost = conn.execute(
            text(
                "SELECT count(*) FILTER (WHERE NOT EXISTS "
                "(SELECT 1 FROM job_compensation c WHERE c.job_id = j.id)), "
                "count(*) FILTER (WHERE (coalesce((j.salary->>'min')::numeric, 0) > 0 "
                "OR coalesce((j.salary->>'max')::numeric, 0) > 0) AND NOT EXISTS "
                "(SELECT 1 FROM job_compensation c WHERE c.job_id = j.id "
                "AND (c.amount_min IS NOT NULL OR c.amount_max IS NOT NULL))) FROM job j"
            )
        ).one()
        if unread or lost:
            return UpgradeCheck(
                "Compensation",
                FAIL,
                f"{unread} jobs not read, {lost} with a salary but no amounts "
                "(run `jobradar db upgrade` again to read them)",
            )
        return UpgradeCheck("Compensation", PASS, "every job read; every stated salary kept")

    def _locations(self, conn: Connection) -> UpgradeCheck:
        """0017b: every job processed; v1 remote jobs stay remote; worldwide needs evidence."""
        has = conn.scalar(text("SELECT to_regclass('job_remote_eligibility') IS NOT NULL"))
        if not has:
            return UpgradeCheck("Locations", NOT_YET, "arrives with migration 0017b")
        unread, lost_remote, unproven = conn.execute(
            text(
                "SELECT count(*) FILTER (WHERE processing_version = 0), "
                "count(*) FILTER (WHERE remote_type = 'remote' AND work_arrangement <> 'remote'), "
                "count(*) FILTER (WHERE remote_scope = 'worldwide' AND NOT EXISTS "
                "(SELECT 1 FROM job_remote_eligibility e WHERE e.job_id = job.id "
                "AND e.kind = 'worldwide')) FROM job"
            )
        ).one()
        if unread or lost_remote or unproven:
            return UpgradeCheck(
                "Locations",
                FAIL,
                f"{unread} jobs not read, {lost_remote} remote jobs not remote, "
                f"{unproven} worldwide without evidence (run `jobradar db upgrade` again)",
            )
        return UpgradeCheck(
            "Locations", PASS, "every job read; remote kept; worldwide only with evidence"
        )

    def _roles(self, conn: Connection) -> UpgradeCheck:
        """0017c: the taxonomy is seeded and every job was classified."""
        has = conn.scalar(text("SELECT to_regclass('job_role_mapping') IS NOT NULL"))
        if not has:
            return UpgradeCheck("Roles", NOT_YET, "arrives with migration 0017c")
        families, unread, mapped, total = conn.execute(
            text(
                "SELECT (SELECT count(*) FROM role_family), "
                "count(*) FILTER (WHERE taxonomy_version = 0), "
                "count(*) FILTER (WHERE EXISTS "
                "(SELECT 1 FROM job_role_mapping m WHERE m.job_id = job.id)), "
                "count(*) FROM job"
            )
        ).one()
        if not families or unread:
            return UpgradeCheck(
                "Roles",
                FAIL,
                f"{families} role families, {unread} jobs not classified "
                "(run `jobradar db upgrade` again)",
            )
        return UpgradeCheck(
            "Roles", PASS, f"every job classified; {mapped} of {total} in a role family"
        )

    def _career(self, conn: Connection) -> UpgradeCheck:
        """0018b: every user whose preferences list skills has them on the career profile."""
        has = conn.scalar(text("SELECT to_regclass('candidate_skill') IS NOT NULL"))
        if not has:
            return UpgradeCheck("Career profile", NOT_YET, "arrives with migration 0018b")
        missing, skills = conn.execute(
            text(
                "SELECT (SELECT count(*) FROM preference_revision p WHERE p.is_current AND "
                "jsonb_array_length(coalesce(p.body->'profile'->'skills', '[]'::jsonb)) "
                "+ jsonb_array_length(coalesce(p.body->'profile'->'core_skills', '[]'::jsonb)) > 0 "
                "AND NOT EXISTS (SELECT 1 FROM candidate_skill c WHERE c.user_id = p.user_id)), "
                "(SELECT count(*) FROM candidate_skill WHERE NOT removed_by_user)"
            )
        ).one()
        if missing:
            return UpgradeCheck(
                "Career profile", FAIL,
                f"{missing} user(s) have skills in preferences but none on the career profile "
                "(run `jobradar db upgrade` again)",
            )  # fmt: skip
        return UpgradeCheck("Career profile", PASS, f"{skills} skills on career profiles")

    def _search_prefs(self, conn: Connection) -> UpgradeCheck:
        """0018c: every user with a preferences document has search settings."""
        has = conn.scalar(text("SELECT to_regclass('user_search_preference') IS NOT NULL"))
        if not has:
            return UpgradeCheck("Preferences", NOT_YET, "arrives with migration 0018c")
        missing, places = conn.execute(
            text(
                "SELECT (SELECT count(*) FROM preference_revision p WHERE p.is_current AND "
                "p.user_id IS NOT NULL AND NOT EXISTS "
                "(SELECT 1 FROM user_search_preference s WHERE s.user_id = p.user_id)), "
                "(SELECT count(*) FROM user_location_preference)"
            )
        ).one()
        if missing:
            return UpgradeCheck(
                "Preferences", FAIL,
                f"{missing} user(s) have a preferences document but no search settings "
                "(run `jobradar db upgrade` again)",
            )  # fmt: skip
        return UpgradeCheck("Preferences", PASS, f"{places} preferred locations")

    def _scoring(self, conn: Connection) -> UpgradeCheck:
        """0018d: one active scoring version, the one the code computes."""
        has = conn.scalar(text("SELECT to_regclass('scoring_config') IS NOT NULL"))
        if not has:
            return UpgradeCheck("Matching", NOT_YET, "arrives with migration 0018d")
        active = list(
            conn.scalars(text("SELECT version FROM scoring_config WHERE status = 'active'"))
        )
        if active != [SCORING_VERSION]:
            return UpgradeCheck(
                "Matching",
                FAIL,
                f"active scoring {active or 'none'}, code computes {SCORING_VERSION}",
            )
        return UpgradeCheck("Matching", PASS, f"scoring {SCORING_VERSION} active")

    def _schema(self, conn: Connection) -> UpgradeCheck:
        current = conn.scalar(text("SELECT version_num FROM alembic_version"))
        head = self._head()
        if head and current != head:
            return UpgradeCheck("Schema", FAIL, f"at {current}, code expects {head}")
        return UpgradeCheck("Schema", PASS, f"at {current}")

    def _rows(self, conn: Connection) -> UpgradeCheck:
        base = self._baseline()
        if base is None:
            return UpgradeCheck(
                "Row conservation", FAIL, "no backup from before the upgrade to compare with"
            )
        name, before = base
        lost: list[str] = []
        compared = 0
        for table, count in sorted(before.items()):
            now_table = RENAMED.get(table, table)
            if conn.scalar(text("SELECT to_regclass(:t)"), {"t": f"public.{now_table}"}) is None:
                lost.append(f"{now_table} missing")
                continue
            now = int(conn.scalar(text(f'SELECT count(*) FROM "{now_table}"')) or 0)  # noqa: S608
            compared += 1
            if now < count:
                lost.append(f"{now_table} {count} → {now}")
        if lost:
            return UpgradeCheck("Row conservation", FAIL, f"vs {name}: {'; '.join(lost)}")
        return UpgradeCheck(
            "Row conservation", PASS, f"{compared} tables, none smaller than in {name}"
        )

    def _ownership(self, conn: Connection) -> UpgradeCheck:
        missing = []
        for table in sorted(USER_OWNED):
            query = f'SELECT count(*) FROM "{table}" WHERE user_id IS NULL'  # noqa: S608
            if int(conn.scalar(text(query)) or 0):
                missing.append(table)
        if missing:
            return UpgradeCheck("Ownership", FAIL, f"rows without a user in {', '.join(missing)}")
        return UpgradeCheck("Ownership", PASS, f"every row of {len(USER_OWNED)} tables has a user")

    def _telegram(self, conn: Connection) -> UpgradeCheck:
        rows: list[Any] = list(
            conn.execute(
                text(
                    "SELECT a.telegram_user_id, a.chat_id, u.role FROM telegram_account a "
                    "JOIN app_user u ON u.id = a.user_id WHERE a.unlinked_at IS NULL"
                )
            )
        )
        if not rows:
            return UpgradeCheck("Telegram", PASS, "no linked account (nothing to keep)")
        if len(rows) == 1 and rows[0].role == "admin":
            return UpgradeCheck("Telegram", PASS, "the linked chat is kept and owned by the owner")
        return UpgradeCheck("Telegram", FAIL, f"{len(rows)} active links; expected the owner's")

    def _sign_in(self, session: Session) -> UpgradeCheck:
        owner = session.get(OwnerAccount, 1)
        if owner is None:
            return UpgradeCheck("Sign-in", PASS, "no web password set yet")
        hashes = list(
            session.scalars(
                select(UserIdentity.password_hash).where(UserIdentity.provider == "password")
            )
        )
        if hashes == [owner.password_hash]:
            return UpgradeCheck("Sign-in", PASS, "owner password hash identical")
        return UpgradeCheck("Sign-in", FAIL, "the owner's password identity differs")
