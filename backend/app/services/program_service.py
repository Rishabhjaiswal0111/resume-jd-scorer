"""The programmes candidates belong to (docs/adr/0015): a short list the team keeps, e.g.
"MBA 2027 · Marketing". A candidate picks one at sign-up; analytics groups by it."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError, ValidationFailedError
from app.db.models import Program, User
from app.schemas.programs import ProgramItem


class ProgramExistsError(AppError):
    code = "PROGRAM_EXISTS"
    http_status = 409


class ProgramInUseError(AppError):
    code = "PROGRAM_IN_USE"
    http_status = 409


def tidy(name: str) -> str:
    return " ".join(name.split())


async def list_programs(session: AsyncSession) -> list[ProgramItem]:
    rows = (await session.execute(select(Program).order_by(func.lower(Program.name)))).scalars()
    return [ProgramItem(id=p.id, name=p.name) for p in rows]


async def get(session: AsyncSession, program_id: UUID) -> Program:
    program = await session.get(Program, program_id)
    if program is None:
        raise NotFoundError("Programme not found")
    return program


async def _taken(session: AsyncSession, name: str, other_than: UUID | None = None) -> bool:
    stmt = select(Program.id).where(func.lower(Program.name) == name.lower())
    if other_than is not None:
        stmt = stmt.where(Program.id != other_than)
    return (await session.execute(stmt)).first() is not None


async def create(session: AsyncSession, user: User | None, name: str) -> ProgramItem:
    name = tidy(name)
    if not name:
        raise ValidationFailedError("Enter a programme name")
    if await _taken(session, name):
        raise ProgramExistsError(f"“{name}” is already on the list")
    program = Program(name=name, created_by=user.id if user else None)
    session.add(program)
    await session.commit()
    return ProgramItem(id=program.id, name=program.name)


async def find_or_create(session: AsyncSession, name: str) -> Program:
    """For the demo seed: the programme with this name, made if new."""
    name = tidy(name)
    found = (
        await session.execute(select(Program).where(func.lower(Program.name) == name.lower()))
    ).scalar_one_or_none()
    if found is not None:
        return found
    program = Program(name=name)
    session.add(program)
    await session.flush()
    return program


async def rename(session: AsyncSession, program_id: UUID, name: str) -> ProgramItem:
    program = await get(session, program_id)
    name = tidy(name)
    if not name:
        raise ValidationFailedError("Enter a programme name")
    if await _taken(session, name, other_than=program.id):
        raise ProgramExistsError(f"“{name}” is already on the list")
    program.name = name
    await session.commit()
    return ProgramItem(id=program.id, name=program.name)


async def delete(session: AsyncSession, program_id: UUID) -> None:
    """Only an empty programme: students keep theirs (move them first)."""
    program = await get(session, program_id)
    members = (
        await session.execute(
            select(func.count()).select_from(User).where(User.program_id == program.id)
        )
    ).scalar_one()
    if members:
        raise ProgramInUseError(
            f"{members} student{'s' if members != 1 else ''} belong to it; it can't be removed"
        )
    await session.delete(program)
    await session.commit()
