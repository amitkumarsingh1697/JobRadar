"""Durable task queue and shared per-host request spacing

Expand only (ADR-V2-004, DATA_MODEL §13 `task` and `host_rate`, EB-022).

* ``task``: work the server does in the background (owner requests today, collection
  in M2.3b) survives a restart. Workers claim with ``FOR UPDATE SKIP LOCKED`` and hold
  a lease they renew; a lease that runs out (the process died) makes the task
  claimable again. Failures retry with backoff up to ``max_attempts``, then the task
  is ``dead``. ``idempotency_key`` is unique among unfinished tasks. ``result`` keeps
  the small summary the web page and Telegram show (not in the plan; added).
* ``host_rate``: the last request time per host, so every process spaces its requests
  to a host the same way.

No existing data changes. Planned as 0015b; it follows 0016b because 0015/0016 merged
first.

Revision ID: 0016c
Revises: 0016b
Create Date: 2026-12-08 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016c"
down_revision: str | None = "0016b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

QUEUES = "('collect','process','match','notify','user','maintenance')"
STATUSES = "('queued','running','succeeded','failed','retrying','dead','cancelled')"
OPEN = "status IN ('queued','running','retrying')"


def upgrade() -> None:
    op.create_table(
        "task",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("queue", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("status", sa.String(12), server_default="queued", nullable=False),
        sa.Column("priority", sa.SmallInteger(), server_default="100", nullable=False),
        sa.Column("attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("max_attempts", sa.SmallInteger(), server_default="3", nullable=False),
        sa.Column(
            "run_after", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("locked_by", sa.String(100), nullable=True),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(f"queue IN {QUEUES}", name=op.f("ck_task_queue")),
        sa.CheckConstraint(f"status IN {STATUSES}", name=op.f("ck_task_status")),
        sa.CheckConstraint("attempts >= 0 AND max_attempts >= 1", name=op.f("ck_task_attempts")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_task_user_id_app_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_task")),
    )
    op.create_index(
        "ix_task_claim",
        "task",
        ["queue", "priority", "run_after"],
        postgresql_where=sa.text("status IN ('queued','retrying')"),
    )
    op.create_index(
        "ix_task_lease",
        "task",
        ["locked_until"],
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_index(
        "ux_task_idem",
        "task",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text(OPEN),
    )
    op.create_index("ix_task_user_created", "task", ["user_id", sa.text("created_at DESC")])
    op.create_table(
        "host_rate",
        sa.Column("host", sa.String(255), nullable=False),
        sa.Column("last_request_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("host", name=op.f("pk_host_rate")),
    )


def downgrade() -> None:
    op.drop_table("host_rate")
    op.drop_index("ix_task_user_created", table_name="task")
    op.drop_index("ux_task_idem", table_name="task")
    op.drop_index("ix_task_lease", table_name="task")
    op.drop_index("ix_task_claim", table_name="task")
    op.drop_table("task")
