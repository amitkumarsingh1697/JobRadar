"""Applications per user: surrogate key, (user_id, job_id) unique, per-user idempotency

Expand only (DATABASE_MIGRATIONS §4, KNOWN_ISSUES KI-10, EB-022).

* ``application`` was keyed by ``job_id``: a second user tracking a job the first user
  already tracked collided on the primary key. It gains an ``id`` (uuid, backfilled)
  as its primary key and a unique ``(user_id, job_id)``; ``job_id`` keeps its own index
  for joins from ``job``.
* ``application_event.idempotency_key`` was unique across every user. It becomes
  unique per user, ``(user_id, idempotency_key)``.

No row changes. Before this revision each job had at most one application, so every
existing row keeps its owner and its history. The ``stage``/``outcome`` reshape and
the ``job_match`` split follow in 0016b (M2.2b).

Downgrade refuses when two users track the same job (it cannot key by job again
without dropping one of them).

Revision ID: 0016a
Revises: 0015
Create Date: 2026-12-08 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016a"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "application",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
    )
    op.drop_constraint("pk_application", "application", type_="primary")
    op.create_primary_key("pk_application", "application", ["id"])
    op.create_unique_constraint(
        "uq_application_user_id_job_id", "application", ["user_id", "job_id"]
    )
    op.create_index("ix_application_job_id", "application", ["job_id"])

    op.drop_constraint("uq_application_event_idempotency_key", "application_event", type_="unique")
    op.create_unique_constraint(
        "uq_application_event_user_id_idempotency_key",
        "application_event",
        ["user_id", "idempotency_key"],
    )


def downgrade() -> None:
    bind = op.get_bind()
    shared = bind.execute(
        sa.text(
            "SELECT count(*) FROM (SELECT job_id FROM application GROUP BY job_id "
            "HAVING count(*) > 1) s"
        )
    ).scalar_one()
    keys = bind.execute(
        sa.text(
            "SELECT count(*) FROM (SELECT idempotency_key FROM application_event "
            "GROUP BY idempotency_key HAVING count(*) > 1) s"
        )
    ).scalar_one()
    if shared or keys:
        raise RuntimeError(
            f"0016a downgrade refused: {shared} job(s) tracked by more than one user, "
            f"{keys} idempotency key(s) used by more than one user"
        )
    op.drop_constraint(
        "uq_application_event_user_id_idempotency_key", "application_event", type_="unique"
    )
    op.create_unique_constraint(
        "uq_application_event_idempotency_key", "application_event", ["idempotency_key"]
    )
    op.drop_index("ix_application_job_id", table_name="application")
    op.drop_constraint("uq_application_user_id_job_id", "application", type_="unique")
    op.drop_constraint("pk_application", "application", type_="primary")
    op.create_primary_key("pk_application", "application", ["job_id"])
    op.drop_column("application", "id")
