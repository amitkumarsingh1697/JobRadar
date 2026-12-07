"""Job lifecycle and per-user job_match (expand, dual-write)

Expand only (DATABASE_MIGRATIONS §4–§5, DATA_MODEL §8–§9, CANONICAL §3, §5; EB-023).

* ``job`` gains ``lifecycle_status``, ``lifecycle_changed_at``, ``closure_evidence`` and
  ``reopened_count``. The status is backfilled from v1 ``verification_state``; until the
  collection pipeline writes lifecycle itself (M2.3), the trigger
  ``job_lifecycle_sync`` derives it whenever v1 code changes ``verification_state``,
  and counts reopenings. ``job_lifecycle_event`` records every change in ``job_event``
  (and ``created`` for new jobs). Existing jobs get no back-dated events.
* ``job_match`` (user-owned, RLS) holds one user's evaluation of one job. The owner's
  row for every job is backfilled from the v1 columns on ``job`` and its current
  ``job_score``; v1 evaluation keeps writing both (dual-write) until reads move and the
  contract migration (0022) drops the job columns. Applications with v1 status
  ``skipped`` become ``user_state = 'dismissed'`` (CANONICAL §9).

Validation inside the revision: every job has the owner's match and a lifecycle status.

Revision ID: 0016b
Revises: 0016a
Create Date: 2026-12-08 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016b"
down_revision: str | None = "0016a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIFECYCLE = (
    "discovered",
    "open_unverified",
    "open_verified",
    "stale",
    "restricted",
    "removed_from_source",
    "closed",
    "expired",
    "rejected_invalid",
)
ENDED = ("removed_from_source", "closed", "expired")
EVENT_KINDS = (
    "created",
    "lifecycle_changed",
    "reopened",
    "content_changed",
    "merged",
    "split",
    "apply_url_changed",
)
ELIGIBILITY = ("eligible", "likely_eligible", "unknown", "ineligible")
SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"

FROM_VERIFICATION = """CASE {col}
    WHEN 'verified_open' THEN 'open_verified'
    WHEN 'likely_open' THEN 'open_unverified'
    WHEN 'unverified' THEN 'open_unverified'
    WHEN 'temporarily_unavailable' THEN 'stale'
    WHEN 'restricted' THEN 'restricted'
    WHEN 'closed' THEN 'closed' END"""


def _in(values: Sequence[str]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    conn = op.get_bind()

    # ---------------------------------------------------------------- lifecycle
    op.add_column("job", sa.Column("lifecycle_status", sa.String(20), nullable=True))
    op.add_column(
        "job", sa.Column("lifecycle_changed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "job",
        sa.Column("closure_evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "job",
        sa.Column("reopened_count", sa.SmallInteger(), server_default="0", nullable=False),
    )
    op.execute(
        sa.text(
            "UPDATE job SET lifecycle_status = "  # noqa: S608 (constant SQL)
            + FROM_VERIFICATION.format(col="verification_state")
            + ", lifecycle_changed_at = coalesce(verification_checked_at, last_seen_at)"
        )
    )
    op.alter_column("job", "lifecycle_status", nullable=False)
    op.alter_column("job", "lifecycle_changed_at", nullable=False)
    op.create_check_constraint(
        op.f("ck_job_lifecycle_status"), "job", f"lifecycle_status IN {_in(LIFECYCLE)}"
    )
    op.create_index(
        "ix_job_lifecycle_first_seen",
        "job",
        ["lifecycle_status", sa.text("first_seen_at DESC")],
    )

    op.create_table(
        "job_event",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("from_status", sa.String(20), nullable=True),
        sa.Column("to_status", sa.String(20), nullable=True),
        sa.Column("source_run_id", sa.UUID(), nullable=True),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(f"kind IN {_in(EVENT_KINDS)}", name=op.f("ck_job_event_kind")),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_event_job_id_job"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_event")),
    )
    op.create_index("ix_job_event_job_id_at", "job_event", ["job_id", "at"])

    # Derive lifecycle from v1 verification and count reopenings (any writer).
    op.execute(
        sa.text(
            f"""
CREATE FUNCTION job_lifecycle_sync() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.lifecycle_status IS NULL THEN
            NEW.lifecycle_status := {FROM_VERIFICATION.format(col="NEW.verification_state")};
        END IF;
        NEW.lifecycle_changed_at := coalesce(NEW.lifecycle_changed_at, now());
        RETURN NEW;
    END IF;
    IF NEW.verification_state IS DISTINCT FROM OLD.verification_state
       AND NEW.lifecycle_status IS NOT DISTINCT FROM OLD.lifecycle_status THEN
        NEW.lifecycle_status := {FROM_VERIFICATION.format(col="NEW.verification_state")};
    END IF;
    IF NEW.lifecycle_status IS DISTINCT FROM OLD.lifecycle_status THEN
        NEW.lifecycle_changed_at := now();
        IF OLD.lifecycle_status IN {_in(ENDED)}
           AND NEW.lifecycle_status IN ('open_verified', 'open_unverified') THEN
            NEW.reopened_count := OLD.reopened_count + 1;
        END IF;
    END IF;
    RETURN NEW;
END $$
"""
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER job_lifecycle_sync BEFORE INSERT OR UPDATE ON job "
            "FOR EACH ROW EXECUTE FUNCTION job_lifecycle_sync()"
        )
    )
    op.execute(
        sa.text(
            f"""
CREATE FUNCTION job_lifecycle_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO job_event (job_id, kind, to_status, detail)
        VALUES (NEW.id, 'created', NEW.lifecycle_status,
                jsonb_build_object('verification_state', NEW.verification_state));
    ELSIF NEW.lifecycle_status IS DISTINCT FROM OLD.lifecycle_status THEN
        INSERT INTO job_event (job_id, kind, from_status, to_status, detail)
        VALUES (NEW.id,
                CASE WHEN OLD.lifecycle_status IN {_in(ENDED)}
                      AND NEW.lifecycle_status IN ('open_verified', 'open_unverified')
                     THEN 'reopened' ELSE 'lifecycle_changed' END,
                OLD.lifecycle_status, NEW.lifecycle_status,
                jsonb_build_object('verification_state', NEW.verification_state));
    END IF;
    RETURN NULL;
END $$
"""  # noqa: S608 (constant SQL)
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER job_lifecycle_event AFTER INSERT OR UPDATE ON job "
            "FOR EACH ROW EXECUTE FUNCTION job_lifecycle_event()"
        )
    )

    # ---------------------------------------------------------------- job_match
    op.create_table(
        "job_match",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("eligibility", sa.String(20), server_default="unknown", nullable=False),
        sa.Column(
            "eligibility_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("geo_eligibility", sa.String(20), server_default="unknown", nullable=False),
        sa.Column("relevance", sa.Numeric(5, 1), nullable=True),
        sa.Column("coverage", sa.Numeric(4, 3), server_default="0", nullable=False),
        sa.Column("preference_fit", sa.Numeric(5, 1), server_default="0", nullable=False),
        sa.Column("rank_score", sa.Numeric(5, 1), server_default="0", nullable=False),
        sa.Column("band", sa.String(10), server_default="weak", nullable=False),
        sa.Column("confidence", sa.String(10), server_default="low", nullable=False),
        sa.Column(
            "role_family_ids",
            postgresql.ARRAY(sa.UUID()),
            server_default=sa.text("'{}'::uuid[]"),
            nullable=False,
        ),
        sa.Column("primary_role_family_id", sa.UUID(), nullable=True),
        sa.Column("salary_status", sa.String(20), nullable=True),
        sa.Column("scoring_version", sa.String(20), server_default="none", nullable=False),
        sa.Column("profile_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("prefs_revision", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "first_matched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_state", sa.String(10), server_default="new", nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            f"eligibility IN {_in(ELIGIBILITY)}", name=op.f("ck_job_match_eligibility")
        ),
        sa.CheckConstraint(
            f"geo_eligibility IN {_in(ELIGIBILITY)}", name=op.f("ck_job_match_geo_eligibility")
        ),
        sa.CheckConstraint(
            "band IN ('strong','good','partial','weak')", name=op.f("ck_job_match_band")
        ),
        sa.CheckConstraint(
            "confidence IN ('high','medium','low')", name=op.f("ck_job_match_confidence")
        ),
        sa.CheckConstraint(
            "user_state IN ('new','seen','dismissed','saved')", name=op.f("ck_job_match_user_state")
        ),
        sa.CheckConstraint(
            "salary_status IN ('meets_floor','below_floor','not_disclosed','not_comparable')",
            name=op.f("ck_job_match_salary_status"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_match_job_id_job"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_job_match_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "job_id", name=op.f("pk_job_match")),
    )
    op.create_index(
        "ix_job_match_feed", "job_match", ["user_id", "eligibility", sa.text("rank_score DESC")]
    )
    op.create_index("ix_job_match_new", "job_match", ["user_id", sa.text("first_matched_at DESC")])
    op.create_index("ix_job_match_job_id", "job_match", ["job_id"])
    op.execute(sa.text('ALTER TABLE "job_match" ENABLE ROW LEVEL SECURITY'))
    op.execute(
        sa.text(f'CREATE POLICY user_isolation ON "job_match" USING ({SCOPE}) WITH CHECK ({SCOPE})')
    )

    owner = conn.scalar(
        sa.text("SELECT id FROM app_user WHERE role = 'admin' ORDER BY created_at LIMIT 1")
    )
    if owner is not None:
        conn.execute(
            sa.text(
                """
INSERT INTO job_match (user_id, job_id, eligibility, eligibility_reasons, geo_eligibility,
                       relevance, coverage, preference_fit, rank_score, band, confidence,
                       scoring_version, prefs_revision, computed_at, first_matched_at,
                       user_state, dismissed_at)
SELECT :owner, j.id,
       CASE j.eligibility WHEN 'eligible' THEN 'eligible' WHEN 'rejected' THEN 'ineligible'
                          ELSE 'unknown' END,
       j.eligibility_reasons,
       CASE j.india_eligibility WHEN 'confirmed' THEN 'eligible'
                                WHEN 'likely' THEN 'likely_eligible'
                                WHEN 'excluded' THEN 'ineligible' ELSE 'unknown' END,
       s.fitness, coalesce(s.fitness_coverage, 0), coalesce(s.priority, 0),
       coalesce(j.priority, 0),
       CASE WHEN s.fitness >= 80 THEN 'strong' WHEN s.fitness >= 65 THEN 'good'
            WHEN s.fitness >= 50 THEN 'partial' ELSE 'weak' END,
       coalesce(s.confidence, 'low'), coalesce(s.scoring_version, 'none'),
       coalesce(s.prefs_revision, 0), coalesce(s.computed_at, j.first_seen_at),
       j.first_seen_at,
       CASE WHEN a.status = 'skipped' THEN 'dismissed' ELSE 'new' END,
       CASE WHEN a.status = 'skipped' THEN a.status_changed_at END
  FROM job j
  LEFT JOIN job_score s ON s.id = j.current_score_id
  LEFT JOIN application a ON a.job_id = j.id AND a.user_id = :owner
"""
            ),
            {"owner": owner},
        )

    counts = conn.execute(
        sa.text(
            "SELECT (SELECT count(*) FROM job) AS jobs, "
            "(SELECT count(*) FROM job_match WHERE user_id = :owner) AS matches, "
            "(SELECT count(*) FROM job WHERE lifecycle_status IS NULL) AS missing"
        ),
        {"owner": owner},
    ).one()
    if (owner is not None and counts.jobs != counts.matches) or counts.missing:
        raise RuntimeError(f"0016b backfill mismatch: {dict(counts._mapping)}")


def downgrade() -> None:
    op.execute(sa.text('DROP POLICY IF EXISTS user_isolation ON "job_match"'))
    op.drop_table("job_match")
    op.execute(sa.text("DROP TRIGGER IF EXISTS job_lifecycle_event ON job"))
    op.execute(sa.text("DROP TRIGGER IF EXISTS job_lifecycle_sync ON job"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS job_lifecycle_event()"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS job_lifecycle_sync()"))
    op.drop_table("job_event")
    op.drop_index("ix_job_lifecycle_first_seen", table_name="job")
    op.drop_constraint(op.f("ck_job_lifecycle_status"), "job", type_="check")
    op.drop_column("job", "reopened_count")
    op.drop_column("job", "closure_evidence")
    op.drop_column("job", "lifecycle_changed_at")
    op.drop_column("job", "lifecycle_status")
