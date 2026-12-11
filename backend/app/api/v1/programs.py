"""Programmes candidates belong to (docs/adr/0015), per institute (docs/adr/0018).

GET is public for the sign-up form, and needs the institute's code (?code=): without a
right code it lists nothing, so no institute's list is readable by anyone. A signed-in
team account gets its own institute's list. Changing it is for the team."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import staff_user
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.schemas.programs import InstituteLookup, ProgramInput, ProgramItem
from app.services import auth_service, program_service

router = APIRouter(prefix="/programs", tags=["programs"])


async def _viewer(request: Request, session: AsyncSession, settings: Settings) -> User | None:
    token = request.cookies.get(settings.session_cookie_name)
    return await auth_service.user_for_token(session, token) if token else None


@router.get("", response_model=list[ProgramItem])
async def list_programs(
    request: Request,
    code: str | None = None,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[ProgramItem]:
    """The programmes of the institute with this code; a signed-in account's own institute's
    without one."""
    org = await program_service.institute_for_code(session, code)
    if org is not None:
        return await program_service.list_programs(session, org.id)
    viewer = await _viewer(request, session, settings)
    if viewer is not None and viewer.organization_id is not None:
        # The team, or a student of the institute (to switch their own programme).
        return await program_service.list_programs(session, viewer.organization_id)
    return []


@router.get("/institute", response_model=InstituteLookup)
async def institute(code: str, session: AsyncSession = Depends(get_session)) -> InstituteLookup:
    """The sign-up form checks a code: the institute's name if it is right."""
    org = await program_service.institute_for_code(session, code)
    return InstituteLookup(found=org is not None, name=org.name if org else None)


@router.post("", response_model=ProgramItem, status_code=201)
async def create(
    body: ProgramInput,
    user: User = Depends(staff_user),
    session: AsyncSession = Depends(get_session),
) -> ProgramItem:
    """409 PROGRAM_EXISTS when the name (ignoring case) is taken in this institute."""
    return await program_service.create(session, user, body.name)


@router.patch("/{program_id}", response_model=ProgramItem)
async def rename(
    program_id: UUID,
    body: ProgramInput,
    user: User = Depends(staff_user),
    session: AsyncSession = Depends(get_session),
) -> ProgramItem:
    return await program_service.rename(session, user, program_id, body.name)


@router.delete("/{program_id}", status_code=204)
async def delete(
    program_id: UUID,
    user: User = Depends(staff_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """409 PROGRAM_IN_USE while students belong to it."""
    await program_service.delete(session, user, program_id)
