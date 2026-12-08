"""Resume storage: ``resume`` and ``resume_extraction`` (user-owned, row-level security)

Expand only (DATA_MODEL §3, RESUME_INTELLIGENCE, API-RES-*; EB-030).

* ``resume`` describes an uploaded file. The original is encrypted with the data key
  and kept under ``data/resumes/<user>/<id>.bin``; ``storage_key`` names that file and
  ``nonce`` + ``key_id`` open it. ``sha256`` is of the plaintext, so the same file
  uploaded twice by one user is recognised.
* ``resume_extraction`` holds what the deterministic extractor found, one row per
  extractor version. The extracted text is stored encrypted (``text_ciphertext``).
* Both are user-owned: row-level security as in 0013.

Revision ID: 0018a
Revises: 0017c
Create Date: 2026-12-10 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018a"
down_revision: str | None = "0017c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
RESUME_STATUSES = "'uploaded','scanning','rejected','extracting','extracted','failed','archived'"
REJECTIONS = (
    "'too_large','bad_type','malware','encrypted_pdf','no_text','too_many_pages',"
    "'unsafe_document','parse_timeout'"
)


def _isolate(table: str) -> None:
    op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
    op.execute(
        sa.text(f'CREATE POLICY user_isolation ON "{table}" USING ({SCOPE}) WITH CHECK ({SCOPE})')
    )


def upgrade() -> None:
    op.create_table(
        "resume",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("file_name", sa.String(length=200), nullable=False),
        sa.Column("mime_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=True),
        sa.Column("nonce", sa.LargeBinary(), nullable=True),
        sa.Column("key_id", sa.String(length=16), nullable=False),
        sa.Column("status", sa.Text(), server_default="uploaded", nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("page_count", sa.SmallInteger(), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880",
                           name=op.f("ck_resume_size_bytes")),
        sa.CheckConstraint("page_count IS NULL OR page_count BETWEEN 1 AND 10",
                           name=op.f("ck_resume_page_count")),
        sa.CheckConstraint(f"status IN ({RESUME_STATUSES})", name=op.f("ck_resume_status")),
        sa.CheckConstraint(f"rejection_reason IS NULL OR rejection_reason IN ({REJECTIONS})",
                           name=op.f("ck_resume_rejection_reason")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_resume_user_id_app_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume")),
    )  # fmt: skip
    op.create_index(
        "ux_resume_primary", "resume", ["user_id"], unique=True,
        postgresql_where=sa.text("is_primary"),
    )  # fmt: skip
    op.create_index("ux_resume_user_sha", "resume", ["user_id", "sha256"], unique=True)
    op.create_table(
        "resume_extraction",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("resume_id", sa.UUID(), nullable=False),
        sa.Column("extractor_version", sa.String(length=20), nullable=False),
        sa.Column("llm_model", sa.String(length=100), nullable=True),
        sa.Column("text_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("text_nonce", sa.LargeBinary(), nullable=True),
        sa.Column("key_id", sa.String(length=16), nullable=True),
        sa.Column("sections", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("field_confidence", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("warnings", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("status IN ('succeeded','partial','failed')",
                           name=op.f("ck_resume_extraction_status")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_resume_extraction_user_id_app_user")),
        sa.ForeignKeyConstraint(["resume_id"], ["resume.id"], ondelete="CASCADE",
                                name=op.f("fk_resume_extraction_resume_id_resume")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resume_extraction")),
        sa.UniqueConstraint("resume_id", "extractor_version",
                            name=op.f("uq_resume_extraction_resume_id_extractor_version")),
    )  # fmt: skip
    op.create_index("ix_resume_extraction_user_id", "resume_extraction", ["user_id"])
    _isolate("resume")
    _isolate("resume_extraction")


def downgrade() -> None:
    op.drop_index("ix_resume_extraction_user_id", table_name="resume_extraction")
    op.drop_table("resume_extraction")
    op.drop_index("ux_resume_user_sha", table_name="resume")
    op.drop_index("ux_resume_primary", table_name="resume")
    op.drop_table("resume")
