"""Opening skills: the named skills an opening asks for, with weights
(app/openings/skills.py). Filled by `make openings-rederive` and every sync after.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-27 14:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("openings", sa.Column("skills", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("openings", "skills")
