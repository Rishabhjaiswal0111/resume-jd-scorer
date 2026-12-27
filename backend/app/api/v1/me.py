"""A candidate's own account: their resume, the jobs the team published, their match and
the job's interview prep (docs/adr/0015). Candidates only: the team gets 403."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import candidate_user
from app.api.uploads import inline_file, read_pdf
from app.core.config import Settings, get_settings
from app.core.errors import PdfScannedError, PdfTooLargeError, PdfUnreadableError
from app.db.models import User
from app.db.session import get_session, get_sessionmaker
from app.schemas.engagement import ItemFlag, PortalReport, PortalView
from app.schemas.fixes import ResumeFixesView
from app.schemas.me import (
    AddJobInput,
    Feed,
    FollowInput,
    Follows,
    Gaps,
    MatchRequest,
    MyJobDetail,
    MyJobs,
    MyProfile,
    MyResume,
    OpenSearchInput,
    OpenSearchResult,
    ProfileUpdate,
    ResumePreview,
    TrackedJobDetail,
    TrackedJobs,
    TrackerInput,
)
from app.schemas.plans import MyPlan, PlanOffer
from app.schemas.practice import PracticeUpdate, PracticeView
from app.services import (
    applicant_service,
    plan_view_service,
    resume_fix_service,
    student_service,
)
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


@router.get("/plan", response_model=MyPlan)
async def my_plan(
    user: User = Depends(candidate_user), session: AsyncSession = Depends(get_session)
) -> MyPlan:
    """My plan: what's included, what's left this month, the trial's end."""
    return await plan_view_service.my_plan(session, user)


@router.get("/plans", response_model=list[PlanOffer])
async def plans(
    user: User = Depends(candidate_user), session: AsyncSession = Depends(get_session)
) -> list[PlanOffer]:
    """The student plans on offer, with prices and limits."""
    return await plan_view_service.student_offers(session, user)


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
    try:
        pdf = await read_pdf(resume, settings)
        if not pdf.data:
            raise PdfUnreadableError("Empty file", details={"reason": "empty"})
        return await applicant_service.add_resume(
            session, get_storage(), settings, user, pdf, make_default=make_default
        )
    except (PdfUnreadableError, PdfScannedError, PdfTooLargeError) as error:
        # The same code, in words for a student: PDF only, and what to do.
        raise applicant_service.resume_problem(
            error, settings.max_upload_bytes, settings.max_pdf_pages
        ) from error


@router.get("/resumes/{resume_id}", response_model=ResumePreview)
async def resume_preview(
    resume_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> ResumePreview:
    """One of my resumes as we read it (what the match check sees)."""
    document, text = await applicant_service.resume_preview(session, get_storage(), user, resume_id)
    return ResumePreview(
        id=resume_id, filename=document.original_filename, page_count=document.page_count, text=text
    )


@router.get("/resumes/{resume_id}/file", response_class=Response)
async def resume_file(
    resume_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """The PDF itself, for the in-page preview."""
    document, _ = await applicant_service.resume_preview(session, get_storage(), user, resume_id)
    return inline_file(document, await get_storage().get(document.storage_key))


@router.delete("/resumes/{resume_id}", response_model=list[MyResume])
async def remove_resume(
    resume_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> list[MyResume]:
    """Take a resume out of my library (not the default; checked jobs keep theirs)."""
    return await applicant_service.remove_resume(session, get_storage(), user, resume_id)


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


# ---------------------------------------------------------------- the student's own flow
# (docs/adr/0018). Students on their own plan; an institute's students get 403 on the
# feed, Open Search and adding jobs (their institute publishes jobs for them).


@router.get("/follows", response_model=Follows)
async def follows(
    user: User = Depends(candidate_user), session: AsyncSession = Depends(get_session)
) -> Follows:
    """Companies to follow, those with the most new fresher jobs this week first."""
    return await student_service.follows(session, user)


@router.put("/follows", response_model=Follows)
async def set_follows(
    body: FollowInput,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> Follows:
    """Free: up to 10, changed once a week. 402 LIMIT_REACHED otherwise."""
    return await student_service.set_follows(session, user, body.company_keys)


@router.get("/feed", response_model=Feed)
async def feed(
    track: str | None = None,
    q: str | None = Query(default=None, max_length=120),
    family: str | None = None,
    city: str | None = None,
    seniority: str | None = None,
    sort: Literal["new", "fit"] = "new",
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Feed:
    """Openings for you. Free: followed companies + Open Search, 24 h after we find them.
    `sort=fit`: most of your resume's words first."""
    return await student_service.feed(
        session,
        get_storage(),
        settings,
        user,
        track=track or None,
        q=q,
        family=family or None,
        city=city or None,
        seniority=seniority or None,
        sort=sort,
    )


@router.post("/open-search", response_model=OpenSearchResult)
async def open_search(
    body: OpenSearchInput,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpenSearchResult:
    """Search job boards (one page, up to 10 jobs). A search run recently by anyone is free;
    else it counts one of your searches. 503 OPEN_SEARCH_UNAVAILABLE when it can't run."""
    return await student_service.open_search(
        session, get_sessionmaker(), get_storage(), settings, user, body.query
    )


@router.get("/tracked", response_model=TrackedJobs)
async def tracked(
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> TrackedJobs:
    """Jobs you added, newest first, each with its match, readiness and tracker."""
    return await student_service.tracked(session, settings, user)


@router.post("/tracked", response_model=TrackedJobDetail, status_code=202)
async def add_job(
    body: AddJobInput,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> TrackedJobDetail:
    """Add an opening or a pasted JD: it is read, matched, and prep made in the background.
    Counts one job added. 402 LIMIT_REACHED when this month's jobs are used."""
    detail = await student_service.add_job(session, get_storage(), settings, user, body)
    get_worker().wake()
    return detail


@router.get("/tracked/{job_id}", response_model=TrackedJobDetail)
async def tracked_one(
    job_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> TrackedJobDetail:
    return await student_service.tracked_one(session, settings, user, job_id, get_storage())


@router.post("/tracked/{job_id}/recheck", response_model=TrackedJobDetail, status_code=202)
async def recheck(
    job_id: UUID,
    body: MatchRequest | None = None,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> TrackedJobDetail:
    """Check again with another resume (at most 3 re-checks per job)."""
    detail = await student_service.recheck(
        session, get_storage(), settings, user, job_id, body.resume_id if body else None
    )
    get_worker().wake()
    return detail


@router.delete("/tracked/{job_id}", status_code=204)
async def remove_job(
    job_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await student_service.remove_job(session, user, job_id)


@router.put("/tracked/{job_id}/tracker", response_model=TrackedJobDetail)
async def set_tracker(
    job_id: UUID,
    body: TrackerInput,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> TrackedJobDetail:
    _, jc, _ = await student_service.own_application(session, user, job_id)
    await student_service.set_tracker(session, user, jc, body.status)
    return await student_service.tracked_one(session, settings, user, job_id, get_storage())


@router.get("/tracked/{job_id}/prep", response_model=PortalView)
async def own_prep(
    job_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> PortalView:
    return await student_service.own_prep(session, user, job_id)


@router.post("/tracked/{job_id}/prep/events", status_code=204)
async def own_prep_events(
    job_id: UUID,
    report: PortalReport,
    request: Request,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await student_service.own_prep_events(
        session, user, job_id, report, request.headers.get("user-agent")
    )


@router.post("/tracked/{job_id}/prep/report", status_code=204)
async def own_prep_report(
    job_id: UUID,
    body: ItemFlag,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    await student_service.own_prep_flag(session, user, job_id, body)


@router.get("/tracked/{job_id}/practice", response_model=PracticeView)
async def own_practice(
    job_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> PracticeView:
    return await student_service.own_practice(session, user, job_id)


@router.patch("/tracked/{job_id}/practice/{key}", response_model=PracticeView)
async def save_own_practice(
    job_id: UUID,
    key: str,
    body: PracticeUpdate,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> PracticeView:
    return await student_service.save_own_practice(session, user, job_id, key, body)


@router.put("/jobs/{opening_id}/tracker", status_code=204)
async def set_published_tracker(
    opening_id: UUID,
    body: TrackerInput,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """The tracker on a published job you checked."""
    jc = await student_service.application_for_opening(session, user, opening_id)
    await student_service.set_tracker(session, user, jc, body.status)


@router.get("/gaps", response_model=Gaps)
async def gaps(
    user: User = Depends(candidate_user), session: AsyncSession = Depends(get_session)
) -> Gaps:
    """What your resume doesn't show, across every job you checked (Free: the top one)."""
    return await student_service.gaps(session, user)


# ---------------------------------------------------------------- resume fixes (ADR-0019)


@router.get("/jobs/{opening_id}/fixes", response_model=ResumeFixesView)
async def fixes(
    opening_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> ResumeFixesView:
    """How to fix my resume for this job (status "none" until asked for)."""
    jc, job = await applicant_service.application(session, user, opening_id)
    return await resume_fix_service.view(session, user, jc, job)


@router.post("/jobs/{opening_id}/fixes", response_model=ResumeFixesView, status_code=202)
async def request_fixes(
    opening_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> ResumeFixesView:
    """Write fixes for my checked resume (once per check; poll the GET)."""
    jc, job = await applicant_service.application(session, user, opening_id)
    view = await resume_fix_service.request(session, user, jc, job)
    get_worker().wake()
    return view


@router.get("/tracked/{job_id}/fixes", response_model=ResumeFixesView)
async def own_fixes(
    job_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> ResumeFixesView:
    _, jc, job = await student_service.own_application(session, user, job_id)
    return await resume_fix_service.view(session, user, jc, job)


@router.post("/tracked/{job_id}/fixes", response_model=ResumeFixesView, status_code=202)
async def request_own_fixes(
    job_id: UUID,
    user: User = Depends(candidate_user),
    session: AsyncSession = Depends(get_session),
) -> ResumeFixesView:
    _, jc, job = await student_service.own_application(session, user, job_id)
    view = await resume_fix_service.request(session, user, jc, job)
    get_worker().wake()
    return view
