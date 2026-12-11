"""An institute's own settings (docs/adr/0018): its plan and usage, students, team,
invite code and per-student cap. Team accounts of an institute only; changes need its
admin (org_admin)."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_org_admin, staff_user
from app.core.errors import NotFoundError
from app.db.models import User
from app.db.session import get_session
from app.schemas.plans import CapInput, InstituteOverview, MyPlan, StaffInput, StaffMember
from app.services import institute_service, plan_view_service

router = APIRouter(prefix="/institute", tags=["institute"])


def _org(user: User) -> object:
    if user.organization_id is None:
        raise NotFoundError("You're not in an institute")
    return user.organization_id


@router.get("", response_model=InstituteOverview)
async def overview(
    user: User = Depends(staff_user), session: AsyncSession = Depends(get_session)
) -> InstituteOverview:
    _org(user)
    return await plan_view_service.institute_overview(session, user)


@router.get("/plan", response_model=MyPlan)
async def plan(
    user: User = Depends(staff_user), session: AsyncSession = Depends(get_session)
) -> MyPlan:
    """The plan whose limits apply to this team (banners, "N checks left")."""
    return await plan_view_service.my_plan(session, user)


@router.post("/code", response_model=InstituteOverview)
async def new_code(
    user: User = Depends(require_org_admin), session: AsyncSession = Depends(get_session)
) -> InstituteOverview:
    """A new invite code; the old one stops working."""
    assert user.organization_id is not None  # noqa: S101 - require_org_admin
    await institute_service.new_code(session, user, user.organization_id)
    return await plan_view_service.institute_overview(session, user)


@router.put("/student-cap", response_model=InstituteOverview)
async def student_cap(
    body: CapInput,
    user: User = Depends(require_org_admin),
    session: AsyncSession = Depends(get_session),
) -> InstituteOverview:
    assert user.organization_id is not None  # noqa: S101 - require_org_admin
    await institute_service.set_student_cap(
        session, user, user.organization_id, body.per_student_cap
    )
    return await plan_view_service.institute_overview(session, user)


@router.post("/staff", response_model=StaffMember, status_code=201)
async def add_staff(
    body: StaffInput,
    user: User = Depends(require_org_admin),
    session: AsyncSession = Depends(get_session),
) -> StaffMember:
    """402 LIMIT_REACHED past the plan's team accounts; 409 EMAIL_TAKEN."""
    assert user.organization_id is not None  # noqa: S101 - require_org_admin
    made = await institute_service.add_staff(
        session,
        user,
        user.organization_id,
        email=body.email,
        name=body.name,
        password=body.password,
        role=body.role,
    )
    return StaffMember(id=str(made.id), name=made.name, email=made.email, role=made.role)
