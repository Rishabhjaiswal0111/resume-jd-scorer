"""prep fetches: fresh (the recruiter asked for the latest)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-26

Stored searches are now reused with no expiry, so the same JD spends YouTube / Google News
calls once however many candidates open it. `fresh` marks a gathering the recruiter asked
for with Refresh: it asks every source again (and keeps the stored result for a search
that fails). Existing rows are ordinary gatherings (false).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "prep_fetches",
        sa.Column("fresh", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("prep_fetches", "fresh")
