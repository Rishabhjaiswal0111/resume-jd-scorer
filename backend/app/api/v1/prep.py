"""Prep material settings shared by the whole team: the blocked videos and articles."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.prep import BlockedItem
from app.services import prep_service

router = APIRouter(prefix="/prep", tags=["prep"])


@router.get("/blocked", response_model=list[BlockedItem])
async def blocked(session: AsyncSession = Depends(get_session)) -> list[BlockedItem]:
    """Every blocked link, newest first."""
    return await prep_service.list_blocked(session)


@router.delete("/blocked", status_code=204)
async def unblock(
    url: str = Query(min_length=8, max_length=2000),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Allow a blocked link again (jobs whose searches found it show it again)."""
    await prep_service.unblock(session, url)
