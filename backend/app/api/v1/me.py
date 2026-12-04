"""A candidate's own account: their resume, the jobs the team published, their match and
the job's interview prep (docs/adr/0015). Candidates only: the team gets 403."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import candidate_user
from app.api.uploads import read_pdf
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.schemas.engagement import ItemFlag, PortalReport, PortalView
from app.schemas.me import (
    MatchRequest,
    MyJobDetail,
    MyJobs,
    MyProfile,
    MyResume,
    ProfileUpdate,
)
from app.schemas.practice import PracticeUpdate, PracticeView
from app.services import applicant_service
from app.services.worker import get_worker
from app.storage import get_storage

router = APIRouter(prefix="/me", tags=["me"], dependencies=[Depends(candidate_user)])


@router.get("/profile", response_model=MyProfile)
async def my_profile(user: User = Depends(candidate_user)) -> MyProfile:
    return applicant_service.profile(user)


@router.patch("/profile", response_model=MyProfile)
async def update_profile(
    body: ProfileUpdate,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> MyProfile:
    """Name and degree / programme (the hiring team sees both)."""
    return await applicant_service.update_profile(session, user, body)


@router.get("/resumes", response_model=list[MyResume])
async def my_resumes(
    user: User = Depends(candidate_user), session: AsyncSession = Depends(get_session)
) -> list[MyResume]:
    """My resumes, the default first."""
    return await applicant_service.my_resumes(session, get_storage(), user)


@router.post("/resumes", response_model=MyResume, status_code=201)
async def add_resume(
    resume: UploadFile = File(...),
    make_default: bool = Form(False),
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MyResume:
    """Add a resume (PDF). The first one is the default; `make_default` makes this one it.
    Jobs already checked keep the resume they were checked with."""
    pdf = await read_pdf(resume, settings)
    return await applicant_service.add_resume(
        session, get_storage(), settings, user, pdf, make_default=make_default
    )


@router.post("/resumes/{resume_id}/default", response_model=list[MyResume])
async def set_default_resume(
    resume_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> list[MyResume]:
    return await applicant_service.set_default(session, get_storage(), user, resume_id)


@router.get("/jobs", response_model=MyJobs)
async def my_jobs(
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MyJobs:
    """The jobs the hiring team published, with your match where you checked it."""
    return await applicant_service.my_jobs(session, settings, user)


@router.get("/jobs/{opening_id}", response_model=MyJobDetail)
async def my_job(
    opening_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MyJobDetail:
    return await applicant_service.my_job(session, settings, user, opening_id)


@router.post("/jobs/{opening_id}/match", response_model=MyJobDetail, status_code=202)
async def check_match(
    opening_id: UUID,
    body: MatchRequest | None = None,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MyJobDetail:
    """Check one of your resumes (default unless `resume_id`) against this job, scored in
    the background (poll the job).
    422 RESUME_MISSING without a resume, 409 OPENING_CLOSED for a closed job, 409
    RESUME_IN_USE when the identical PDF is another account's application."""
    detail = await applicant_service.check_match(
        session, get_storage(), settings, user, opening_id, body.resume_id if body else None
    )
    get_worker().wake()
    return detail


@router.get("/jobs/{opening_id}/prep", response_model=PortalView)
async def prep(
    opening_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> PortalView:
    """The job's interview prep, as the hiring team approved it."""
    return await applicant_service.prep(session, user, opening_id)


@router.post("/jobs/{opening_id}/prep/events", status_code=204)
async def prep_events(
    opening_id: UUID,
    report: PortalReport,
    request: Request,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await applicant_service.prep_events(
        session, user, opening_id, report, request.headers.get("user-agent")
    )


@router.post("/jobs/{opening_id}/prep/report", status_code=204)
async def prep_report(
    opening_id: UUID,
    body: ItemFlag,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await applicant_service.prep_flag(session, user, opening_id, body)


@router.get("/jobs/{opening_id}/practice", response_model=PracticeView)
async def practice(
    opening_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> PracticeView:
    """Likely interview questions for this job, what your resume doesn't show first
    (docs/adr/0016). 404 before your match is checked or when the team turned it off."""
    return await applicant_service.practice(session, user, opening_id)


@router.patch("/jobs/{opening_id}/practice/{key}", response_model=PracticeView)
async def save_practice(
    opening_id: UUID,
    key: str,
    body: PracticeUpdate,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> PracticeView:
    """Tick a question practised and/or keep notes on it (only you see the notes)."""
    return await applicant_service.save_practice(session, user, opening_id, key, body)
