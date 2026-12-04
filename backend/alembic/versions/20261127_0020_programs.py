"""programs

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-27 12:00:00

docs/adr/0015 (amended): a candidate belongs to one programme from a list the team keeps
(e.g. "MBA 2027 · Marketing"), so analytics can group students by programme.
- programs: the list; names unique ignoring case.
- users.program_id replaces the free-text users.program. Every distinct value already
  typed becomes a programme (spacing tidied), and its candidates point at it.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "programs",
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_programs_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_programs")),
    )
    op.create_index("uq_programs_lower_name", "programs", [sa.text("lower(name)")], unique=True)
    op.add_column("users", sa.Column("program_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_users_program_id_programs"), "users", "programs", ["program_id"], ["id"]
    )
    op.create_index(op.f("ix_users_program_id"), "users", ["program_id"])
    # Existing free text -> programmes (one per distinct value, ignoring case and spacing).
    op.execute(
        """
        INSERT INTO programs (id, name)
        SELECT gen_random_uuid(), min(tidy) FROM (
            SELECT regexp_replace(btrim(program), '\\s+', ' ', 'g') AS tidy FROM users
            WHERE program IS NOT NULL AND btrim(program) <> ''
        ) t GROUP BY lower(tidy)
        """
    )
    op.execute(
        """
        UPDATE users u SET program_id = p.id FROM programs p
        WHERE u.program IS NOT NULL
          AND lower(regexp_replace(btrim(u.program), '\\s+', ' ', 'g')) = lower(p.name)
        """
    )
    op.drop_column("users", "program")


def downgrade() -> None:
    op.add_column("users", sa.Column("program", sa.Text(), nullable=True))
    op.execute("UPDATE users u SET program = p.name FROM programs p WHERE p.id = u.program_id")
    op.drop_index(op.f("ix_users_program_id"), table_name="users")
    op.drop_constraint(op.f("fk_users_program_id_programs"), "users", type_="foreignkey")
    op.drop_column("users", "program_id")
    op.drop_index("uq_programs_lower_name", table_name="programs")
    op.drop_table("programs")
