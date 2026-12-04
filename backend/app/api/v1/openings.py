"""Job openings gathered from careers sites, and the public board of published ones
(HTTP only: parse, delegate, shape). docs/adr/0012."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_admin
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.schemas.openings import (
    BoardInfo,
    BoardOpeningDetail,
    BoardUpdate,
    BoardView,
    OpeningCreate,
    OpeningDetail,
    OpeningInput,
    OpeningJob,
    OpeningList,
    SyncStatus,
)
from app.services import openings_service
from app.services.openings_service import Filters
from app.services.worker import get_worker
from app.storage import get_storage

router = APIRouter(prefix="/openings", tags=["openings"])
board_router = APIRouter(prefix="/board", tags=["board"])


@router.get("", response_model=OpeningList)
async def list_openings(
    q: Annotated[str, Query(max_length=200)] = "",
    track: str | None = None,
    family: str | None = None,
    sector: str | None = None,
    company: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    origin: str | None = None,
    mba: bool = False,
    published: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningList:
    """Recent openings (the last `openings_max_age_days`), newest first, with counts for
    every filter. `published=true` lists your board instead (any age). `origin`:
    companies (careers sites and added by hand) | global (Global search). Gathering runs
    on a schedule (the worker), when an admin asks (POST /openings/sync) or with
    `make openings`."""
    filters = Filters(
        q=q,
        track=track or None,
        family=family or None,
        sector=sector or None,
        company=company or None,
        city=city or None,
        seniority=seniority or None,
        origin=origin or None,
        mba=mba,
        published=published,
        limit=limit,
        offset=offset,
    )
    return await openings_service.list_openings(session, settings, user, filters)


@router.post("", response_model=OpeningDetail, status_code=201)
async def add_opening(
    body: OpeningCreate,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningDetail:
    """Add an opening by hand (one not on a careers site we read): any team member.
    Published on your candidate page too unless `publish` is false."""
    detail = await openings_service.create_manual(session, get_storage(), settings, user, body)
    get_worker().wake()
    return detail


@router.get("/sync", response_model=SyncStatus | None)
async def get_sync(
    _: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SyncStatus | None:
    """The latest gathering, with each company's result."""
    return await openings_service.sync_status(session, settings, results=True)


@router.post("/sync", response_model=SyncStatus, status_code=202)
async def start_sync(
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> SyncStatus:
    """Gather openings again now (admins only: it reads every company's site).
    409 OPENINGS_SYNC_RUNNING while one runs,
    409 OPENINGS_SYNC_TOO_SOON within openings_min_sync_minutes of the last."""
    sync = await openings_service.start_sync(session, settings, trigger="api", user=user)
    openings_service.launch(settings, sync.id)
    status = await openings_service.sync_status(session, settings, sync, results=False)
    assert status is not None  # noqa: S101 - just created
    return status


@router.patch("/board", response_model=BoardInfo)
async def rename_board(
    body: BoardUpdate,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> BoardInfo:
    """The heading candidates see on your jobs page."""
    return await openings_service.rename_board(session, user, body.title)


@router.get("/{opening_id}", response_model=OpeningDetail)
async def get_opening(
    opening_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningDetail:
    """One opening with its full description (read from its careers page the first time
    for sites whose list leaves it out)."""
    return await openings_service.opening_detail(session, settings, user, opening_id)


@router.put("/{opening_id}", response_model=OpeningDetail)
async def edit_opening(
    opening_id: UUID,
    body: OpeningInput,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningDetail:
    """Change an opening added by hand. 403 unless you added it or are an admin, and for
    openings read from careers sites."""
    return await openings_service.update_manual(session, settings, user, opening_id, body)


@router.post("/{opening_id}/close", response_model=OpeningDetail)
async def close_opening(
    opening_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningDetail:
    """Stop taking applications for an opening added by hand (same rules as editing)."""
    return await openings_service.close_manual(session, settings, user, opening_id)


@router.post("/{opening_id}/reopen", response_model=OpeningDetail)
async def reopen_opening(
    opening_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningDetail:
    """Take applications again for an opening added by hand and closed by the team. 422
    when its last day to apply has passed (edit that first)."""
    return await openings_service.reopen_manual(session, settings, user, opening_id)


@router.put("/{opening_id}/publish", response_model=OpeningJob)
async def publish(
    opening_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpeningJob:
    """Publish the opening to candidates. It is added to your Jobs at the same time, so
    the JD is read and interview prep gathered before anyone applies.
    409 OPENING_CLOSED when it no longer takes applications; 422 when the careers site
    gave no description."""
    job = await openings_service.publish(session, get_storage(), settings, user, opening_id)
    get_worker().wake()
    return OpeningJob(job_id=job.id)


@router.delete("/{opening_id}/publish", status_code=204)
async def archive(
    opening_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Archive: take it off the candidates' list and out of Jobs. Its job, candidates and
    scores are kept; publishing again brings the same job back. Team only (router)."""
    await openings_service.set_published(session, user, opening_id, published=False)


# ---------------------------------------------------------------- public board


@board_router.get("/{token}", response_model=BoardView)
async def board(
    token: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> BoardView:
    """The openings an account published: public, reached by the link's token."""
    return await openings_service.board_view(session, settings, token)


@board_router.get("/{token}/openings/{opening_id}", response_model=BoardOpeningDetail)
async def board_opening(
    token: str,
    opening_id: UUID,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> BoardOpeningDetail:
    return await openings_service.board_opening(session, settings, token, opening_id)
