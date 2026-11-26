"""opening cities, the site's location text, why closed

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-26 18:00:00

openings.location becomes the normalised form ("Bengaluru, Pune"); location_raw keeps the
site's own words and cities the canonical names, for filtering (app/openings/normalize.py).
Existing rows keep their text in location_raw; `make openings-rederive` fills the rest.
openings.closed_reason: why closed_at is set (gone_from_site | closed_by_team).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "openings",
        sa.Column(
            "cities",
            postgresql.ARRAY(sa.String(length=64)),
            server_default="{}",
            nullable=False,
        ),
    )
    op.add_column(
        "openings", sa.Column("location_raw", sa.Text(), server_default="", nullable=False)
    )
    op.add_column("openings", sa.Column("closed_reason", sa.String(length=24), nullable=True))
    op.execute("UPDATE openings SET location_raw = location")
    op.execute(
        "UPDATE openings SET closed_reason = 'gone_from_site' WHERE closed_at IS NOT NULL"
    )
    op.create_index(
        "ix_openings_cities", "openings", ["cities"], unique=False, postgresql_using="gin"
    )
    op.create_check_constraint(
        op.f("ck_openings_closed_has_reason"),
        "openings",
        "(closed_at IS NULL) = (closed_reason IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_openings_closed_reason"),
        "openings",
        "closed_reason IN ('gone_from_site', 'closed_by_team')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_openings_closed_reason"), "openings", type_="check")
    op.drop_constraint(op.f("ck_openings_closed_has_reason"), "openings", type_="check")
    op.drop_index("ix_openings_cities", table_name="openings", postgresql_using="gin")
    op.drop_column("openings", "closed_reason")
    op.drop_column("openings", "location_raw")
    op.drop_column("openings", "cities")
