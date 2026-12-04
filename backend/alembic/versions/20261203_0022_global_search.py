"""global search (jsearch)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-03 15:30:00

docs/adr/0017: job-board openings through JSearch.
- openings.publisher, openings.feed_key: the job board and the feed that found it.
- opening_fetches.status gains 'skipped' (no key, over the monthly credit limit).
- jsearch_calls: one row per real call: the credit ledger and the answer cache.
- the "Global search" feed is added to an already-filled company list (an empty one is
  filled from companies.toml, which has it).
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FEED_SETTINGS = {
    "queries": [
        "graduate engineer trainee",
        "software engineer fresher",
        "management trainee",
        "entry level analyst",
    ],
    "pages_per_query": 1,
    "every_hours": 72,
}


def upgrade() -> None:
    op.add_column("openings", sa.Column("publisher", sa.Text(), nullable=True))
    op.add_column("openings", sa.Column("feed_key", sa.String(length=64), nullable=True))
    op.create_index(op.f("ix_openings_feed_key"), "openings", ["feed_key"], unique=False)

    op.drop_constraint(op.f("ck_opening_fetches_status"), "opening_fetches", type_="check")
    op.create_check_constraint(
        op.f("ck_opening_fetches_status"),
        "opening_fetches",
        "status IN ('ok', 'failed', 'skipped')",
    )

    op.create_table(
        "jsearch_calls",
        sa.Column("feed_key", sa.String(length=64), nullable=False),
        sa.Column("sync_id", sa.Uuid(), nullable=True),
        sa.Column("trigger", sa.String(length=16), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("cache_key", sa.String(length=40), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("jobs", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["sync_id"],
            ["opening_syncs.id"],
            name=op.f("fk_jsearch_calls_sync_id_opening_syncs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jsearch_calls")),
    )
    op.create_index(
        "ix_jsearch_calls_cache_key_created_at",
        "jsearch_calls",
        ["cache_key", "created_at"],
        unique=False,
    )

    op.execute(
        sa.text(
            """INSERT INTO opening_companies (id, key, name, sector, source, settings, enabled,
                                              created_at, updated_at)
               SELECT gen_random_uuid(), 'global-search', 'Global search', 'Global search',
                      'jsearch', CAST(:settings AS jsonb), true, now(), now()
               WHERE EXISTS (SELECT 1 FROM opening_companies)
               ON CONFLICT (key) DO NOTHING"""
        ).bindparams(settings=json.dumps(_FEED_SETTINGS))
    )


def downgrade() -> None:
    op.execute("DELETE FROM opening_companies WHERE source = 'jsearch'")
    op.execute("DELETE FROM openings WHERE source = 'jsearch'")
    op.execute("DELETE FROM opening_fetches WHERE status = 'skipped'")
    op.drop_index("ix_jsearch_calls_cache_key_created_at", table_name="jsearch_calls")
    op.drop_table("jsearch_calls")
    op.drop_constraint(op.f("ck_opening_fetches_status"), "opening_fetches", type_="check")
    op.create_check_constraint(
        op.f("ck_opening_fetches_status"), "opening_fetches", "status IN ('ok', 'failed')"
    )
    op.drop_index(op.f("ix_openings_feed_key"), table_name="openings")
    op.drop_column("openings", "feed_key")
    op.drop_column("openings", "publisher")
