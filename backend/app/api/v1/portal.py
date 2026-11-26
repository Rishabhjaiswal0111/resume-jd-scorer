"""The candidate's prep portal: public, reached by the invite token in the link."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.engagement import ItemFlag, PortalReport, PortalView
from app.services import engagement_service

router = APIRouter(prefix="/portal", tags=["portal"])


@router.get("/{token}", response_model=PortalView)
async def portal(
    token: str,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PortalView:
    """The job's interview-prep pack for the candidate. Records nothing (see events)."""
    return await engagement_service.portal_view(session, settings, token)


@router.post("/{token}/events", status_code=204)
async def portal_events(
    token: str,
    report: PortalReport,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> None:
    """What the page saw the candidate do. Sent with fetch or navigator.sendBeacon."""
    await engagement_service.record(session, token, report, request.headers.get("user-agent"))


@router.post("/{token}/report", status_code=204)
async def portal_report(
    token: str, body: ItemFlag, session: AsyncSession = Depends(get_session)
) -> None:
    """The candidate flags a video or article as not relevant, inappropriate, misleading or
    broken. The recruiter sees it and can remove it for everyone."""
    await engagement_service.flag(session, token, body)
