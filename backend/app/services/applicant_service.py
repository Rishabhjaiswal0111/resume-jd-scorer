"""A candidate's own account (docs/adr/0015): sign up, upload a resume, see the jobs the
team published, check their match against one, and open its interview prep.

How it maps onto the team's data:
- A published opening belongs to the team member who published it first (the earliest
  OpeningShare). "Check my match" makes that opening a job in their workspace (the same
  job "Add to Jobs" makes) and adds the candidate to it as an application (source
  "applied"), so it is scored, ranked and tracked exactly like an uploaded resume.
- The application's candidate row is owned by that team member and linked to the account
  (candidates.user_id); it carries the account's name. A candidate keeps a library of
  resumes (candidate_resumes) with one default, and can check each job with any of them:
  checking again with another resume re-points the same application at it and scores it
  again, so there is one application per account and job.
- Prep uses the application's portal (engagement_service), so the recruiter's approval,
  hidden / blocked items, switched-off sections and activity tracking all apply. A prep
  link row is made for the application (its token is never shown) so the team's
  "revoke" also closes the candidate's access.
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError, OpeningClosedError, ValidationFailedError
from app.core.logging import get_logger
from app.core.security import hash_password, new_session_token, token_hash
from app.db.models import (
    Candidate,
    CandidateResume,
    Document,
    Job,
    JobCandidate,
    Opening,
    OpeningBoard,
    OpeningShare,
    PrepInvite,
    Program,
    ScoringRun,
    User,
)
from app.schemas.engagement import ItemFlag, PortalReport, PortalView
from app.schemas.me import (
    MatchBrief,
    MatchRequirement,
    MatchView,
    MyJob,
    MyJobDetail,
    MyJobs,
    MyProfile,
    MyResume,
    ProfileUpdate,
    SignupRequest,
)
from app.schemas.openings import BoardOpening
from app.schemas.practice import PracticeUpdate, PracticeView
from app.services import (
    candidate_service,
    engagement_service,
    openings_service,
    practice_service,
    program_service,
)
from app.services.auth_service import get_user_by_email
from app.services.document_service import ingest_pdf, load_text
from app.services.run_view import display_verdict, run_detail, whole_score
from app.services.scoring_service import PdfInput
from app.storage.base import Storage

log = get_logger(__name__)


class EmailTakenError(AppError):
    code = "EMAIL_TAKEN"
    http_status = 409


class ResumeMissingError(AppError):
    code = "RESUME_MISSING"
    http_status = 422


class ResumeInUseError(AppError):
    """The same PDF (byte for byte) is another account's application to this team:
    resumes are stored once per file, so it can't be told apart from theirs."""

    code = "RESUME_IN_USE"
    http_status = 409


# ---------------------------------------------------------------- account


async def signup(session: AsyncSession, body: SignupRequest) -> User:
    """A new candidate account. Never makes a team account: those come from `make` only."""
    email = body.email.strip().lower()
    if "@" not in email:
        raise ValidationFailedError("Enter a valid email address")
    if await get_user_by_email(session, email) is not None:
        raise EmailTakenError("An account with this email already exists. Sign in instead.")
    program_id = await _program_id(session, body.program_id)
    user = User(
        email=email,
        name=" ".join(body.name.split()),
        password_hash=hash_password(body.password),
        is_demo=False,
        role="candidate",
        program_id=program_id,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user, ["program_ref"])
    log.info("candidate_signed_up", user_id=str(user.id))
    return user


async def _program_id(session: AsyncSession, program_id: UUID | None) -> UUID | None:
    """A programme from the team's list: required while the list has any."""
    if program_id is not None:
        await program_service.get(session, program_id)
        return program_id
    if (await session.execute(select(Program.id).limit(1))).first() is not None:
        raise ValidationFailedError("Pick your programme")
    return None


def profile(user: User) -> MyProfile:
    return MyProfile(
        name=user.name, email=user.email, program_id=user.program_id, program=user.program
    )


async def update_profile(session: AsyncSession, user: User, body: ProfileUpdate) -> MyProfile:
    account = await session.get(User, user.id)
    assert account is not None  # noqa: S101 - the signed-in user
    sent = body.model_fields_set
    if "name" in sent and body.name:
        account.name = " ".join(body.name.split())
    if "program_id" in sent:
        account.program_id = await _program_id(session, body.program_id)
    # Applications show the account's name to the team.
    await session.execute(
        update(Candidate).where(Candidate.user_id == account.id).values(name=account.name)
    )
    await session.commit()
    await session.refresh(account, ["program_ref"])
    return profile(account)


async def my_resumes(session: AsyncSession, storage: Storage, user: User) -> list[MyResume]:
    """The candidate's resume library, default first, then newest."""
    used = (
        select(Candidate.resume_document_id, func.count(JobCandidate.id).label("jobs"))
        .join(JobCandidate, JobCandidate.candidate_id == Candidate.id)
        .where(Candidate.user_id == user.id)
        .group_by(Candidate.resume_document_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(CandidateResume, Document, func.coalesce(used.c.jobs, 0))
            .join(Document, Document.id == CandidateResume.document_id)
            .outerjoin(used, used.c.resume_document_id == CandidateResume.document_id)
            .where(CandidateResume.user_id == user.id)
            .order_by(CandidateResume.created_at.desc())
        )
    ).all()
    out = [
        MyResume(
            id=r.id,
            filename=d.original_filename,
            uploaded_at=r.created_at,
            headline=candidate_service.headline(await load_text(storage, d)),
            is_default=d.id == user.resume_document_id,
            jobs=int(jobs),
        )
        for r, d, jobs in rows
    ]
    return sorted(out, key=lambda m: not m.is_default)


async def add_resume(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    user: User,
    pdf: PdfInput,
    *,
    make_default: bool,
) -> MyResume:
    """Add a resume to the library (read and checked like the team's uploads). The first
    one, or `make_default`, becomes the default. Jobs already checked keep theirs."""
    document = await ingest_pdf(
        session, storage, settings, kind="resume", filename=pdf.filename, data=pdf.data
    )
    await session.execute(
        insert(CandidateResume)
        .values(user_id=user.id, document_id=document.id)
        .on_conflict_do_nothing(constraint="uq_candidate_resumes_user_id_document_id")
    )
    account = await session.get(User, user.id)
    assert account is not None  # noqa: S101 - the signed-in user
    if make_default or account.resume_document_id is None:
        account.resume_document_id = document.id
        user.resume_document_id = document.id
    entry_id = (
        await session.execute(
            select(CandidateResume.id).where(
                CandidateResume.user_id == user.id, CandidateResume.document_id == document.id
            )
        )
    ).scalar_one()
    await session.commit()
    return next(r for r in await my_resumes(session, storage, account) if r.id == entry_id)


async def _library_entry(session: AsyncSession, user: User, resume_id: UUID) -> Document:
    row = (
        await session.execute(
            select(Document)
            .join(CandidateResume, CandidateResume.document_id == Document.id)
            .where(CandidateResume.id == resume_id, CandidateResume.user_id == user.id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("Resume not found")
    return row


async def set_default(
    session: AsyncSession, storage: Storage, user: User, resume_id: UUID
) -> list[MyResume]:
    document = await _library_entry(session, user, resume_id)
    account = await session.get(User, user.id)
    assert account is not None  # noqa: S101 - the signed-in user
    account.resume_document_id = document.id
    user.resume_document_id = document.id
    await session.commit()
    return await my_resumes(session, storage, account)


# ---------------------------------------------------------------- published jobs


def _publishers() -> Any:
    """Each published opening with the account that published it first."""
    return (
        select(
            OpeningShare.opening_id,
            OpeningBoard.owner_id,
            func.row_number()
            .over(partition_by=OpeningShare.opening_id, order_by=OpeningShare.created_at)
            .label("n"),
        )
        .join(OpeningBoard, OpeningBoard.id == OpeningShare.board_id)
        .subquery()
    )


async def _published(
    session: AsyncSession, opening_id: UUID | None = None
) -> list[tuple[Opening, UUID]]:
    pub = _publishers()
    stmt = (
        select(Opening, pub.c.owner_id)
        .join(pub, pub.c.opening_id == Opening.id)
        .where(pub.c.n == 1)
        .order_by(
            (Opening.closed_at.is_not(None)) | (Opening.closes_at < datetime.now(UTC)),
            Opening.posted_at.desc(),
        )
    )
    if opening_id is not None:
        stmt = stmt.where(Opening.id == opening_id)
    return [(o, owner) for o, owner in (await session.execute(stmt)).all()]


async def _published_one(session: AsyncSession, opening_id: UUID) -> tuple[Opening, UUID]:
    rows = await _published(session, opening_id)
    if not rows:
        raise NotFoundError("Job not found")
    return rows[0]


def _applications_query(user: User) -> Any:
    return (
        select(JobCandidate, Job, Candidate, ScoringRun)
        .join(Candidate, Candidate.id == JobCandidate.candidate_id)
        .join(Job, Job.id == JobCandidate.job_id)
        .outerjoin(ScoringRun, ScoringRun.id == JobCandidate.run_id)
        .where(Candidate.user_id == user.id, Job.opening_id.is_not(None))
        .order_by(JobCandidate.updated_at.desc())
    )


async def _applications(
    session: AsyncSession, user: User, pairs: list[tuple[UUID, UUID]]
) -> dict[UUID, Any]:
    """opening id -> (application, job, candidate, run) on the publisher's job."""
    if not pairs:
        return {}
    owners = dict(pairs)
    rows = (
        await session.execute(_applications_query(user).where(Job.opening_id.in_(list(owners))))
    ).all()
    out: dict[UUID, Any] = {}
    for row in rows:
        job: Job = row[1]
        if job.opening_id is None or owners.get(job.opening_id) != job.owner_id:
            continue
        # Newest first: the application last checked is the candidate's one.
        out.setdefault(job.opening_id, row)
    return out


def _status(jc: JobCandidate, job: Job) -> str:
    if job.status == "failed":
        return "failed"
    return jc.status


def _brief(row: Any) -> MatchBrief:
    jc, job, _, run = row
    scored = run is not None and jc.status == "scored"
    return MatchBrief(
        status=_status(jc, job),
        score=whole_score(run.score) if scored else None,
        verdict=display_verdict((run.breakdown or {}).get("verdict"), run.score)
        if scored
        else None,
        checked_at=jc.updated_at,
    )


def _board(opening: Opening, settings: Settings) -> dict[str, Any]:
    roles = openings_service.load_config(settings).roles
    return BoardOpening(**openings_service._board_item(opening, roles)).model_dump()


async def my_jobs(session: AsyncSession, settings: Settings, user: User) -> MyJobs:
    published = await _published(session)
    apps = await _applications(session, user, [(o.id, owner) for o, owner in published])
    return MyJobs(
        jobs=[
            MyJob(
                **_board(o, settings),
                match=_brief(apps[o.id]) if o.id in apps else None,
            )
            for o, _ in published
        ],
        has_resume=user.resume_document_id is not None,
    )


# The engine's outcomes in candidate words ("Unknown": the resume doesn't say).
_OUTCOME = {"Full Pass": "met", "Partial Pass": "partly", "Fail": "missing", "Unknown": "unclear"}
_FAILED_MESSAGE = "We couldn't check your match this time. Try again in a few minutes."


async def _match_view(session: AsyncSession, user: User, row: Any) -> MatchView:
    jc, _, candidate, run = row
    brief = _brief(row)
    document = await session.get(Document, candidate.resume_document_id)
    scored = run is not None and jc.status == "scored"
    detail = await run_detail(session, run.id) if scored else None
    return MatchView(
        **brief.model_dump(),
        summary=detail.role_overlap.summary if detail and detail.role_overlap else None,
        # The role-overlap sentence is the summary: not repeated as a point (as for the team).
        strengths=[p.text for p in detail.pros if p.source != "role_overlap"] if detail else [],
        gaps=[c.text for c in detail.cons if c.source != "role_overlap"] if detail else [],
        requirements=[
            MatchRequirement(
                name=c.name,
                importance=c.importance,
                outcome=_OUTCOME.get(c.outcome, "unclear"),
                found=c.candidate_value,
            )
            for c in detail.criteria
        ]
        if detail
        else [],
        resume_id=(
            await session.execute(
                select(CandidateResume.id).where(
                    CandidateResume.user_id == user.id,
                    CandidateResume.document_id == candidate.resume_document_id,
                )
            )
        ).scalar_one_or_none(),
        resume_filename=document.original_filename if document else "resume.pdf",
        message=_FAILED_MESSAGE if brief.status == "failed" else None,
    )


async def _invite(session: AsyncSession, jc_id: UUID) -> PrepInvite | None:
    return (
        await session.execute(select(PrepInvite).where(PrepInvite.job_candidate_id == jc_id))
    ).scalar_one_or_none()


async def _prep_open(session: AsyncSession, jc: JobCandidate, job: Job) -> bool:
    if not job.prep_shown:
        return False
    invite = await _invite(session, jc.id)
    return invite is None or invite.revoked_at is None


async def my_job(
    session: AsyncSession, settings: Settings, user: User, opening_id: UUID
) -> MyJobDetail:
    opening, owner = await _published_one(session, opening_id)
    await openings_service.ensure_description(session, settings, opening)
    opening, owner = await _published_one(session, opening_id)
    row = (await _applications(session, user, [(opening.id, owner)])).get(opening.id)
    return MyJobDetail(
        **_board(opening, settings),
        description=opening.description,
        match=_brief(row) if row else None,
        match_detail=await _match_view(session, user, row) if row else None,
        prep_available=row is not None and await _prep_open(session, row[0], row[1]),
    )


async def check_match(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    user: User,
    opening_id: UUID,
    resume_id: UUID | None = None,
) -> MyJobDetail:
    """Apply with one of my resumes (the default unless `resume_id` names another),
    scored in the background. Checking again with the same resume changes nothing unless
    the last check failed; with another, the same application is scored again."""
    opening, owner_id = await _published_one(session, opening_id)
    if openings_service.closed_reason(opening) is not None:
        raise OpeningClosedError("This job no longer takes applications")
    if resume_id is not None:
        chosen: Document | None = await _library_entry(session, user, resume_id)
    elif user.resume_document_id is not None:
        chosen = await session.get(Document, user.resume_document_id)
    else:
        chosen = None
    if chosen is None:
        raise ResumeMissingError("Upload your resume first")
    document_id = chosen.id
    publisher = await session.get(User, owner_id)
    assert publisher is not None  # noqa: S101 - FK
    job = await openings_service.create_job(session, storage, settings, publisher, opening_id)
    job_id = job.id
    taken = (
        await session.execute(
            select(Candidate.user_id).where(
                Candidate.owner_id == owner_id,
                Candidate.resume_document_id == document_id,
                Candidate.user_id.is_not(None),
                Candidate.user_id != user.id,
            )
        )
    ).first()
    if taken is not None:
        raise ResumeInUseError(
            "This exact resume file is already used by another account. "
            "Save your resume again as a new PDF and upload that."
        )
    document = await session.get(Document, document_id)
    assert document is not None  # noqa: S101 - FK
    candidate = await candidate_service.upsert_candidate(session, storage, publisher, document)
    if candidate.user_id is None:
        candidate.user_id = user.id
    if candidate.user_id == user.id:
        candidate.name = user.name  # the team sees who applied, not a name read from a PDF
    candidate_id = candidate.id

    row = (await _applications(session, user, [(opening_id, owner_id)])).get(opening_id)
    same = (
        await session.execute(
            select(JobCandidate).where(
                JobCandidate.job_id == job_id, JobCandidate.candidate_id == candidate_id
            )
        )
    ).scalar_one_or_none()
    jc_id: UUID
    if same is not None:  # this resume is on the job already (applied, or the team added it)
        jc_id = same.id
        if same.status == "failed":
            await _requeue(session, same.id, candidate_id)
    elif row is None:
        await session.execute(
            insert(JobCandidate)
            .values(job_id=job_id, candidate_id=candidate_id, status="queued", source="applied")
            .on_conflict_do_nothing(constraint="uq_job_candidates_job_id_candidate_id")
        )
        jc_id = (
            await session.execute(
                select(JobCandidate.id).where(
                    JobCandidate.job_id == job_id, JobCandidate.candidate_id == candidate_id
                )
            )
        ).scalar_one()
    else:  # another resume: the same application, scored again
        jc_id = row[0].id
        await _requeue(session, jc_id, candidate_id)

    if await _invite(session, jc_id) is None:
        now = datetime.now(UTC)
        session.add(
            PrepInvite(
                job_candidate_id=jc_id,
                token_hash=token_hash(new_session_token()),  # never shown: account access
                expires_at=now + timedelta(days=settings.prep_invite_days),
            )
        )
    await session.commit()
    log.info("candidate_applied", job_id=str(job_id), job_candidate_id=str(jc_id))
    return await my_job(session, settings, user, opening_id)


async def _requeue(session: AsyncSession, jc_id: UUID, candidate_id: UUID) -> None:
    await session.execute(
        update(JobCandidate)
        .where(JobCandidate.id == jc_id)
        .values(
            candidate_id=candidate_id,
            status="queued",
            run_id=None,
            error_code=None,
            error_message=None,
            claimed_at=None,
            queued_at=func.now(),
            started_at=None,
            finished_at=None,
            updated_at=func.now(),
        )
    )


# ---------------------------------------------------------------- prep


async def _prep_application(
    session: AsyncSession, user: User, opening_id: UUID
) -> tuple[PrepInvite | None, JobCandidate, Job]:
    opening, owner = await _published_one(session, opening_id)
    row = (await _applications(session, user, [(opening.id, owner)])).get(opening.id)
    if row is None:
        raise NotFoundError("Check your match for this job first")
    jc, job = row[0], row[1]
    invite = await _invite(session, jc.id)
    if invite is not None and invite.revoked_at is not None:
        raise NotFoundError("The hiring team turned off prep for you on this job")
    return invite, jc, job


async def prep(session: AsyncSession, user: User, opening_id: UUID) -> PortalView:
    _, jc, job = await _prep_application(session, user, opening_id)
    return await engagement_service.application_portal(session, jc, job)


async def prep_events(
    session: AsyncSession,
    user: User,
    opening_id: UUID,
    report: PortalReport,
    user_agent: str | None,
) -> None:
    invite, jc, job = await _prep_application(session, user, opening_id)
    await engagement_service.record_for(session, invite, jc, job, report, user_agent)


async def prep_flag(session: AsyncSession, user: User, opening_id: UUID, body: ItemFlag) -> None:
    _, jc, job = await _prep_application(session, user, opening_id)
    await engagement_service.flag_for(session, jc, job, body)


# ---------------------------------------------------------------- practice (docs/adr/0016)


async def practice(session: AsyncSession, user: User, opening_id: UUID) -> PracticeView:
    _, jc, job = await _prep_application(session, user, opening_id)
    return await practice_service.candidate_view(session, jc, job)


async def save_practice(
    session: AsyncSession, user: User, opening_id: UUID, key: str, body: PracticeUpdate
) -> PracticeView:
    _, jc, job = await _prep_application(session, user, opening_id)
    return await practice_service.save(session, jc, job, key, body)
