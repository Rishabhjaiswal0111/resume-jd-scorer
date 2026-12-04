"""Global search settings (HTTP only): job-board openings through JSearch, apart from
the company list. Recruiters see it; only admins change or run it. docs/adr/0017."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_admin
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.schemas.openings import GlobalSearchDetail, GlobalSearchFields, TestResult
from app.services import global_search_service as service

router = APIRouter(prefix="/openings/global-search", tags=["global search"])


@router.get("", response_model=GlobalSearchDetail)
async def get_global_search(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> GlobalSearchDetail:
    """The searches, the schedule, credits this month and the latest runs."""
    return await service.detail(session, settings, user)


@router.put("", response_model=GlobalSearchDetail)
async def update_global_search(
    body: GlobalSearchFields,
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> GlobalSearchDetail:
    """Admin: change the searches, how deep and how often (enabled=false stops it)."""
    return await service.update(session, settings, user, body)


@router.post("/test", response_model=TestResult)
async def try_global_search(
    body: GlobalSearchFields,
    _: User = Depends(require_admin),
    settings: Settings = Depends(get_settings),
) -> TestResult:
    """Admin: run the first search, 1 page, saving no openings (1 credit, or 0 if cached)."""
    return await service.try_searches(settings, body)


@router.post("/check", status_code=202)
async def run_global_search(
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> None:
    """Admin: run every search now, in the background. 409 while any sync runs."""
    await service.check_now(session, settings, user)
