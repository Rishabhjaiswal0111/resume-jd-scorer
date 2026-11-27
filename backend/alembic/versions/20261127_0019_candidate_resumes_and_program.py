"""candidate resumes and program

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-27 09:00:00

docs/adr/0015 (amended):
- candidate_resumes: a candidate account's resume library; users.resume_document_id stays
  the default. Existing default resumes are copied into the library.
- users.program: the candidate's degree / programme, shown to the hiring team.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "candidate_resumes",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], name=op.f("fk_candidate_resumes_document_id_documents")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_candidate_resumes_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_resumes")),
        sa.UniqueConstraint(
            "user_id", "document_id", name="uq_candidate_resumes_user_id_document_id"
        ),
    )
    op.create_index(op.f("ix_candidate_resumes_user_id"), "candidate_resumes", ["user_id"])
    op.add_column("users", sa.Column("program", sa.Text(), nullable=True))
    op.execute(
        """INSERT INTO candidate_resumes (id, user_id, document_id)
           SELECT gen_random_uuid(), id, resume_document_id FROM users
           WHERE resume_document_id IS NOT NULL"""
    )


def downgrade() -> None:
    op.drop_column("users", "program")
    op.drop_index(op.f("ix_candidate_resumes_user_id"), table_name="candidate_resumes")
    op.drop_table("candidate_resumes")
