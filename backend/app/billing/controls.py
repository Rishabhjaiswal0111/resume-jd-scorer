"""Platform-wide switches (admin console → Controls). Each change is logged in
admin_actions by the console service; reading is one small query."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PausedError
from app.db.models import CONTROL_KEYS, PlatformControl

MESSAGES = {
    "pause_signups": "New sign-ups are paused for a short while. Try again later.",
    "pause_trials": "Trials are paused for a short while.",
    "pause_scoring": "Matching is paused for maintenance. Try again in a few minutes.",
    "pause_open_search": "Open Search is paused for a short while.",
    "pause_prep": "Gathering prep is paused for a short while.",
}


async def states(session: AsyncSession) -> dict[str, PlatformControl | None]:
    rows = {c.key: c for c in (await session.execute(select(PlatformControl))).scalars()}
    return {key: rows.get(key) for key in CONTROL_KEYS}


async def is_on(session: AsyncSession, key: str) -> bool:
    row = (
        await session.execute(select(PlatformControl.on).where(PlatformControl.key == key))
    ).scalar_one_or_none()
    return bool(row)


async def require_off(session: AsyncSession, key: str) -> None:
    if await is_on(session, key):
        raise PausedError(MESSAGES[key], details={"control": key})
