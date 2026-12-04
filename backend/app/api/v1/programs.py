"""Programmes candidates belong to (docs/adr/0015). The list is public (the sign-up form
needs it); changing it is for the team."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import staff_user
from app.db.models import User
from app.db.session import get_session
from app.schemas.programs import ProgramInput, ProgramItem
from app.services import program_service

router = APIRouter(prefix="/programs", tags=["programs"])


@router.get("", response_model=list[ProgramItem])
async def list_programs(session: AsyncSession = Depends(get_session)) -> list[ProgramItem]:
    return await program_service.list_programs(session)


@router.post("", response_model=ProgramItem, status_code=201)
async def create(
    body: ProgramInput,
    user: User = Depends(staff_user),
    session: AsyncSession = Depends(get_session),
) -> ProgramItem:
    """409 PROGRAM_EXISTS when the name (ignoring case) is taken."""
    return await program_service.create(session, user, body.name)


@router.patch("/{program_id}", response_model=ProgramItem)
async def rename(
    program_id: UUID,
    body: ProgramInput,
    _: User = Depends(staff_user),
    session: AsyncSession = Depends(get_session),
) -> ProgramItem:
    return await program_service.rename(session, program_id, body.name)


@router.delete("/{program_id}", status_code=204)
async def delete(
    program_id: UUID,
    _: User = Depends(staff_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """409 PROGRAM_IN_USE while students belong to it."""
    await program_service.delete(session, program_id)
