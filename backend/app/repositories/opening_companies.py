"""SQL for the openings company list (opening_companies).

The list lives in the database so admins can change it from the app. The first time
it is needed (empty table) it is filled from app/openings/companies.toml; after that the
file is only read again by `make openings-import`, which adds companies it doesn't have.
"""

from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import OpeningCompany, User
from app.openings import config as openings_config
from app.openings.careers import company_settings
from app.openings.config import Company

log = get_logger(__name__)


def to_company(row: OpeningCompany) -> Company | None:
    """The row as the connectors' Company, or None if it no longer validates (logged)."""
    try:
        return Company(
            key=row.key,
            name=row.name,
            sector=row.sector,
            source=row.source,
            enabled=row.enabled,
            **(row.settings or {}),
        )
    except ValidationError as error:
        log.warning("opening_company_invalid", key=row.key, error=str(error)[:300])
        return None


async def import_file(session: AsyncSession, settings: Settings, user: User | None = None) -> int:
    """Add the companies in companies.toml that the table doesn't have. Returns how many."""
    cfg = openings_config.load(settings.openings_companies_file, settings.openings_roles_file)
    added = 0
    for c in cfg.companies.company:
        values: dict[str, Any] = {
            "key": c.key,
            "name": c.name,
            "sector": c.sector,
            "source": c.source,
            "settings": company_settings(c),
            "enabled": c.enabled,
            "created_by": user.id if user else None,
            "updated_by": user.id if user else None,
        }
        res = await session.execute(
            insert(OpeningCompany)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["key"])
            .returning(OpeningCompany.id)
        )
        if res.scalar_one_or_none() is not None:
            added += 1
    await session.commit()
    if added:
        log.info("opening_companies_imported", added=added)
    return added


async def ensure_seeded(session: AsyncSession, settings: Settings) -> None:
    if not (await session.execute(select(func.count()).select_from(OpeningCompany))).scalar_one():
        await import_file(session, settings)


async def rows(session: AsyncSession, settings: Settings) -> list[OpeningCompany]:
    await ensure_seeded(session, settings)
    result = await session.execute(select(OpeningCompany).order_by(func.lower(OpeningCompany.name)))
    return list(result.scalars())


async def get_row(session: AsyncSession, key: str) -> OpeningCompany | None:
    return (
        await session.execute(select(OpeningCompany).where(OpeningCompany.key == key))
    ).scalar_one_or_none()


async def companies(
    session: AsyncSession, settings: Settings, *, enabled_only: bool = False
) -> list[Company]:
    out = [to_company(r) for r in await rows(session, settings)]
    return [c for c in out if c is not None and (c.enabled or not enabled_only)]


async def names(session: AsyncSession, settings: Settings) -> dict[str, str]:
    return {r.key: r.name for r in await rows(session, settings)}
