"""manual openings

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-26 17:00:00

openings.created_by: who added an opening by hand (source "manual"). Such openings are
not read from a careers site: they stay until their closing date or until closed.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("openings", sa.Column("created_by", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_openings_created_by_users"),
        "openings",
        "users",
        ["created_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_openings_created_by_users"), "openings", type_="foreignkey")
    op.drop_column("openings", "created_by")
