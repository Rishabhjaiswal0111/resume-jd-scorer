"""opening raw data and closing date

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-26 16:00:00

openings.closes_at: last moment to apply, where the careers site gives it.
openings.raw / raw_detail: everything the source returned for the opening (its list
entry and its own page), so fields not used today are there later without re-reading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("openings", sa.Column("closes_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "openings", sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.add_column(
        "openings",
        sa.Column("raw_detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("openings", "raw_detail")
    op.drop_column("openings", "raw")
    op.drop_column("openings", "closes_at")
