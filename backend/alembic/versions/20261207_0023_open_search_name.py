"""Global search is called "Open Search" on screen: rename the stored name and sector.

The feed row (opening_companies, key global-search) and its jobs (openings.feed_key)
carry the display name as their name / sector; the Published tab's Sector filter shows
it. Code, API paths and keys keep "global search" (docs/adr/0017).

Revision ID: 0023
Revises: 0022
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FEED = "global-search"


def _rename(old: str, new: str) -> None:
    op.execute(
        f"UPDATE opening_companies SET name = '{new}', sector = '{new}' "
        f"WHERE key = '{FEED}' AND name = '{old}'"
    )
    op.execute(f"UPDATE openings SET sector = '{new}' WHERE feed_key = '{FEED}' AND sector = '{old}'")


def upgrade() -> None:
    _rename("Global search", "Open Search")


def downgrade() -> None:
    _rename("Open Search", "Global search")
