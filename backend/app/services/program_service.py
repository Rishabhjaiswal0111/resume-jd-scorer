"""The programmes candidates belong to (docs/adr/0015): a short list each institute keeps,
e.g. "MBA 2027 · Marketing" (docs/adr/0018: per institute). A student picks one at sign-up
after entering their institute's code; analytics groups by it."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import service as billing
from app.core.errors import AppError, LimitReachedError, NotFoundError, ValidationFailedError
from app.db.models import Organization, Program, User
from app.schemas.programs import ProgramItem


class ProgramExistsError(AppError):
    code = "PROGRAM_EXISTS"
    http_status = 409


class ProgramInUseError(AppError):
    code = "PROGRAM_IN_USE"
    http_status = 409


def tidy(name: str) -> str:
    return " ".join(name.split())


async def institute_for_code(session: AsyncSession, code: str | None) -> Organization | None:
    """The institute with this invite code (ignoring case and spaces), or None."""
    cleaned = "".join((code or "").split()).upper()
    if not cleaned:
        return None
    return (
        await session.execute(select(Organization).where(Organization.invite_code == cleaned))
    ).scalar_one_or_none()


async def list_programs(session: AsyncSession, organization_id: UUID | None) -> list[ProgramItem]:
    if organization_id is None:
        return []
    rows = (
        await session.execute(
            select(Program)
            .where(Program.organization_id == organization_id)
            .order_by(func.lower(Program.name))
        )
    ).scalars()
    return [ProgramItem(id=p.id, name=p.name) for p in rows]


async def get(session: AsyncSession, program_id: UUID, organization_id: UUID | None) -> Program:
    """A programme of this institute; another institute's answers 404."""
    program = await session.get(Program, program_id)
    if program is None or program.organization_id != organization_id:
        raise NotFoundError("Programme not found")
    return program


async def _taken(
    session: AsyncSession, organization_id: UUID, name: str, other_than: UUID | None = None
) -> bool:
    stmt = select(Program.id).where(
        Program.organization_id == organization_id, func.lower(Program.name) == name.lower()
    )
    if other_than is not None:
        stmt = stmt.where(Program.id != other_than)
    return (await session.execute(stmt)).first() is not None


def _org(user: User) -> UUID:
    if user.organization_id is None:
        raise ValidationFailedError("Programmes belong to an institute")
    return user.organization_id


async def create(session: AsyncSession, user: User, name: str) -> ProgramItem:
    organization_id = _org(user)
    name = tidy(name)
    if not name:
        raise ValidationFailedError("Enter a programme name")
    if await _taken(session, organization_id, name):
        raise ProgramExistsError(f"“{name}” is already on the list")
    sub = await billing.org_subscription(session, organization_id)
    billing.require_active(sub)
    cap = billing.entitlements(sub).limit("programs")
    if cap is not None:
        count = (
            await session.execute(
                select(func.count()).where(Program.organization_id == organization_id)
            )
        ).scalar_one()
        if count >= cap:
            raise LimitReachedError(
                f"Your plan has room for {cap} programmes",
                details={"meter": "programs", "used": count, "limit": cap, "scope": "plan"},
            )
    program = Program(name=name, organization_id=organization_id, created_by=user.id)
    session.add(program)
    await session.commit()
    return ProgramItem(id=program.id, name=program.name)


async def find_or_create(session: AsyncSession, name: str, organization_id: UUID) -> Program:
    """For the demo seed: this institute's programme with this name, made if new."""
    name = tidy(name)
    found = (
        await session.execute(
            select(Program).where(
                Program.organization_id == organization_id,
                func.lower(Program.name) == name.lower(),
            )
        )
    ).scalar_one_or_none()
    if found is not None:
        return found
    program = Program(name=name, organization_id=organization_id)
    session.add(program)
    await session.flush()
    return program


async def rename(session: AsyncSession, user: User, program_id: UUID, name: str) -> ProgramItem:
    program = await get(session, program_id, _org(user))
    name = tidy(name)
    if not name:
        raise ValidationFailedError("Enter a programme name")
    if await _taken(session, program.organization_id, name, other_than=program.id):
        raise ProgramExistsError(f"“{name}” is already on the list")
    program.name = name
    await session.commit()
    return ProgramItem(id=program.id, name=program.name)


async def delete(session: AsyncSession, user: User, program_id: UUID) -> None:
    """Only an empty programme: students keep theirs (move them first)."""
    program = await get(session, program_id, _org(user))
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
