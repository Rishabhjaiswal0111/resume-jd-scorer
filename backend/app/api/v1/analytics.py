"""Team analytics: what needs doing, the combined numbers, every job and candidate, and
one candidate's profile. Team-wide (docs/adr/0015)."""

from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user
from app.db.models import User
from app.db.session import get_session
from app.schemas.analytics import CandidateProfile, JobAnalytics, TeamAnalytics
from app.services import analytics_service

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("", response_model=TeamAnalytics)
async def overview(
    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)
) -> TeamAnalytics:
    return await analytics_service.overview(session, user)


@router.get("/candidates/{user_id}", response_model=CandidateProfile)
async def candidate(
    user_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> CandidateProfile:
    return await analytics_service.candidate_profile(session, user, user_id)


@router.get("/jobs/{job_id}", response_model=JobAnalytics)
async def job(
    job_id: UUID,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> JobAnalytics:
    """One job's applicants by programme (who matched, who prepared), then each one."""
    return await analytics_service.job_analytics(session, user, job_id)
