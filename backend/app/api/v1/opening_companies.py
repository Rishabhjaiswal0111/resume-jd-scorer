"""The openings company list (HTTP only). Any signed-in recruiter can see it; only an
admin can change it (403 FORBIDDEN otherwise). Candidates never reach it: they have no
account, only the public board link. docs/adr/0013."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_admin
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.schemas.openings import (
    CompanyCreate,
    CompanyDetail,
    CompanyFields,
    CompanyList,
    DetectRequest,
    DetectResult,
    TestResult,
)
from app.services import opening_companies_service as service

router = APIRouter(prefix="/openings/companies", tags=["openings companies"])


@router.get("", response_model=CompanyList)
async def list_companies(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> CompanyList:
    """Every company, its careers page, the last read (when, result, time) and the
    latest syncs with their total time."""
    return await service.list_companies(session, settings, user)


@router.post("", response_model=CompanyDetail, status_code=201)
async def add_company(
    body: CompanyCreate,
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> CompanyDetail:
    """Admin: add a company (read from the next sync, or now with Check)."""
    return await service.create(session, settings, user, body)


@router.post("/detect", response_model=DetectResult)
async def detect(
    body: DetectRequest,
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DetectResult:
    """Admin: the source and identifiers for a pasted careers-page URL."""
    return await service.detect(session, settings, body.url)


@router.post("/test", response_model=TestResult)
async def try_settings(
    body: CompanyFields,
    _: User = Depends(require_admin),
    settings: Settings = Depends(get_settings),
) -> TestResult:
    """Admin: read the careers site with these settings now, saving nothing."""
    return await service.try_settings(settings, body)


@router.get("/{key}", response_model=CompanyDetail)
async def get_company(
    key: str,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> CompanyDetail:
    """One company with its last reads (newest first)."""
    return await service.company_detail(session, settings, user, key)


@router.put("/{key}", response_model=CompanyDetail)
async def update_company(
    key: str,
    body: CompanyFields,
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> CompanyDetail:
    """Admin: change a company (turn it off with enabled=false; its key never changes)."""
    return await service.update(session, settings, user, key, body)


@router.post("/{key}/check", status_code=202)
async def check_now(
    key: str,
    user: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> None:
    """Admin: read this company's careers site now, in the background.
    409 OPENINGS_SYNC_RUNNING while any sync runs."""
    await service.check_now(session, settings, user, key)
