"""candidate accounts and prep controls

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-26 18:00:00

docs/adr/0015:
- users.role gains "candidate" (self sign-up); users.resume_document_id is their resume.
- candidates.user_id links a candidate row to the account that applied;
  job_candidates.source gains "applied".
- jobs.prep_shown / prep_hidden_sections: what candidates may see of the prep pack.
- prep_blocked_items: videos / articles never shown again in any job's pack.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(
        op.f("ck_users_role"), "users", "role IN ('admin', 'recruiter', 'candidate')"
    )
    op.add_column("users", sa.Column("resume_document_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_resume_document_id_documents"),
        "users",
        "documents",
        ["resume_document_id"],
        ["id"],
    )

    op.add_column("candidates", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_candidates_user_id_users"),
        "candidates",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_candidates_user_id"), "candidates", ["user_id"])

    op.drop_constraint(op.f("ck_job_candidates_source"), "job_candidates", type_="check")
    op.create_check_constraint(
        op.f("ck_job_candidates_source"),
        "job_candidates",
        "source IN ('upload', 'search', 'applied')",
    )

    op.add_column(
        "jobs", sa.Column("prep_shown", sa.Boolean(), server_default="true", nullable=False)
    )
    op.add_column(
        "jobs",
        sa.Column(
            "prep_hidden_sections",
            postgresql.ARRAY(sa.String(length=16)),
            server_default="{}",
            nullable=False,
        ),
    )

    op.create_table(
        "prep_blocked_items",
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("blocked_by", sa.Uuid(), nullable=True),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["blocked_by"],
            ["users.id"],
            name=op.f("fk_prep_blocked_items_blocked_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_prep_blocked_items_job_id_jobs"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_prep_blocked_items")),
        sa.UniqueConstraint("url", name="uq_prep_blocked_items_url"),
    )


def downgrade() -> None:
    op.drop_table("prep_blocked_items")
    op.drop_column("jobs", "prep_hidden_sections")
    op.drop_column("jobs", "prep_shown")
    op.execute("DELETE FROM job_candidates WHERE source = 'applied'")
    op.drop_constraint(op.f("ck_job_candidates_source"), "job_candidates", type_="check")
    op.create_check_constraint(
        op.f("ck_job_candidates_source"), "job_candidates", "source IN ('upload', 'search')"
    )
    op.drop_index(op.f("ix_candidates_user_id"), table_name="candidates")
    op.drop_constraint(op.f("fk_candidates_user_id_users"), "candidates", type_="foreignkey")
    op.drop_column("candidates", "user_id")
    op.drop_constraint(op.f("fk_users_resume_document_id_documents"), "users", type_="foreignkey")
    op.drop_column("users", "resume_document_id")
    op.execute("DELETE FROM users WHERE role = 'candidate'")
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_role"), "users", "role IN ('admin', 'recruiter')")
