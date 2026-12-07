"""Source runs, source health events and per-board collection health

Expand only (DATA_MODEL §`source_run`, §`source_health_event`, §`employer_source`,
CANONICAL §12/§13, invariants J-1/J-2, EB-023).

* ``source_run``: one row per employer source (company board) per collection, with the
  fetch outcome (CANONICAL §12), counts and the error class (§13). Only ``succeeded``
  counts as absence evidence (J-1); a collapse in the job count is recorded as
  ``suspect_empty`` (J-2). ``run_id`` links the v1 pipeline run that collected it (not
  in the plan; added because collection still runs inside a pipeline run until it moves
  onto the task queue). ``task_id`` is filled once it does.
* ``source_health_event``: failure, recovered, suspect_empty, schema_change_suspected...
* ``employer_source``: last attempt/success/complete success, consecutive failures,
  health and the last good run, so the scheduler and the admin pages can read them
  without scanning runs.

No existing data changes. Planned in 0015; it follows 0016c.

Revision ID: 0016d
Revises: 0016c
Create Date: 2026-12-08 21:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016d"
down_revision: str | None = "0016c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RUN_STATUSES = (
    "('queued','running','succeeded','partial','suspect_empty','failed',"
    "'rate_limited','blocked','skipped','cancelled')"
)
EVENT_KINDS = (
    "('failure','recovered','degraded','paused','schema_change_suspected',"
    "'suspect_empty','permission_expiring')"
)
HEALTH = "('unknown','ok','degraded','failing','paused')"


def _counter(name: str) -> sa.Column[int]:
    return sa.Column(name, sa.Integer(), server_default="0", nullable=False)


def upgrade() -> None:
    op.create_table(
        "source_run",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("employer_source_id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("task_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(16), server_default="queued", nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        _counter("pages_fetched"),
        _counter("requests"),
        _counter("fetched"),
        _counter("valid"),
        _counter("rejected"),
        _counter("new_jobs"),
        _counter("updated_jobs"),
        _counter("unchanged_jobs"),
        _counter("absent_jobs"),
        sa.Column("previous_count", sa.Integer(), nullable=True),
        sa.Column("http_status_last", sa.SmallInteger(), nullable=True),
        sa.Column("error_kind", sa.String(40), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("adapter_version", sa.String(20), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.CheckConstraint(f"status IN {RUN_STATUSES}", name=op.f("ck_source_run_status")),
        sa.ForeignKeyConstraint(
            ["employer_source_id"],
            ["employer_source.id"],
            name=op.f("fk_source_run_employer_source_id_employer_source"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["run.id"], name=op.f("fk_source_run_run_id_run"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["task.id"], name=op.f("fk_source_run_task_id_task"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_run")),
    )
    op.create_index(
        "ux_source_run_active",
        "source_run",
        ["employer_source_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued','running')"),
    )
    op.create_index(
        "ix_source_run_source_started",
        "source_run",
        ["employer_source_id", sa.text("started_at DESC")],
    )
    op.create_index("ix_source_run_run_id", "source_run", ["run_id"])

    op.create_table(
        "source_health_event",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("employer_source_id", sa.UUID(), nullable=True),
        sa.Column("provider_key", sa.String(40), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("source_run_id", sa.UUID(), nullable=True),
        sa.Column("acknowledged_by", sa.UUID(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"kind IN {EVENT_KINDS}", name=op.f("ck_source_health_event_kind")),
        sa.ForeignKeyConstraint(
            ["employer_source_id"],
            ["employer_source.id"],
            name=op.f("fk_source_health_event_employer_source_id_employer_source"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_run_id"],
            ["source_run.id"],
            name=op.f("fk_source_health_event_source_run_id_source_run"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["acknowledged_by"],
            ["app_user.id"],
            name=op.f("fk_source_health_event_acknowledged_by_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_health_event")),
    )
    op.create_index("ix_source_health_event_at", "source_health_event", [sa.text("at DESC")])
    op.create_index(
        "ix_source_health_event_source_at",
        "source_health_event",
        ["employer_source_id", sa.text("at DESC")],
    )

    with op.batch_alter_table("employer_source") as t:
        t.add_column(sa.Column("parser_version", sa.String(20), nullable=True))
        t.add_column(sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True))
        t.add_column(
            sa.Column("last_complete_success_at", sa.DateTime(timezone=True), nullable=True)
        )
        t.add_column(
            sa.Column("consecutive_failures", sa.Integer(), server_default="0", nullable=False)
        )
        t.add_column(sa.Column("health", sa.Text(), server_default="unknown", nullable=False))
        t.add_column(sa.Column("last_good_run_id", sa.UUID(), nullable=True))
        t.create_check_constraint("health", f"health IN {HEALTH}")
        t.create_foreign_key(
            "fk_employer_source_last_good_run_id_source_run",
            "source_run",
            ["last_good_run_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("employer_source") as t:
        t.drop_constraint("fk_employer_source_last_good_run_id_source_run", type_="foreignkey")
        t.drop_constraint(op.f("ck_employer_source_health"), type_="check")
        for column in (
            "last_good_run_id",
            "health",
            "consecutive_failures",
            "last_complete_success_at",
            "last_success_at",
            "last_attempt_at",
            "parser_version",
        ):
            t.drop_column(column)
    op.drop_index("ix_source_health_event_source_at", table_name="source_health_event")
    op.drop_index("ix_source_health_event_at", table_name="source_health_event")
    op.drop_table("source_health_event")
    op.drop_index("ix_source_run_run_id", table_name="source_run")
    op.drop_index("ix_source_run_source_started", table_name="source_run")
    op.drop_index("ux_source_run_active", table_name="source_run")
    op.drop_table("source_run")
