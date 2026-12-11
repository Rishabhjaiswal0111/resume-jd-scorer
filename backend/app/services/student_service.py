"""The student's own flow (docs/plan-plans-limits-admin-console.md §6, ADR-0018):
follow companies → feed → add a job (an opening, an Open Search result or a pasted JD) →
match, prep and practice → readiness, gaps across jobs, and an application tracker.

A student on their own owns their added jobs (jobs.owner_id = the student): nobody else
sees them, and no team approves their prep. Every counted action goes through the usage
ledger (billing.hold) and every Open Search through student_searches + jsearch_calls.
"""

import hashlib
import re
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.billing import controls
from app.billing import service as billing
from app.core.config import Settings
from app.core.errors import (
    AppError,
    LimitReachedError,
    NotFoundError,
    OpeningClosedError,
    ValidationFailedError,
)
from app.core.logging import get_logger
from app.core.security import new_session_token, token_hash
from app.core.timing import elapsed_ms
from app.db.models import (
    Candidate,
    CandidateResume,
    CriterionEvaluation,
    Document,
    FollowedCompany,
    Job,
    JobCandidate,
    Opening,
    OpeningCompany,
    PrepInvite,
    PrepVisit,
    Rubric,
    ScoringRun,
    StudentSearch,
    UsageEvent,
    User,
)
from app.openings import sources
from app.openings.text import slug
from app.pipeline.extract import normalize_text
from app.schemas.engagement import ItemFlag, PortalReport, PortalView
from app.schemas.me import (
    AddJobInput,
    CompanyChoice,
    Feed,
    FeedOpening,
    Follows,
    Gap,
    Gaps,
    MatchBrief,
    OpenSearchResult,
    Readiness,
    TrackedJob,
    TrackedJobDetail,
    TrackedJobs,
)
from app.schemas.practice import PracticeUpdate, PracticeView
from app.services import (
    applicant_service,
    candidate_service,
    engagement_service,
    global_search_service,
    job_service,
    jsearch_service,
    openings_service,
    plan_view_service,
    practice_service,
)
from app.services.document_service import load_text
from app.storage.base import Storage

log = get_logger(__name__)

FRESHER = ("entry", "intern")
CLOSING_SOON = timedelta(days=2)  # shown to Free at once, so the delay never costs a deadline
FOLLOW_CHANGE_EVERY = timedelta(days=7)
MIN_JD_CHARS = 200
READY_SCORE = 70


# ---------------------------------------------------------------------- helpers


async def _ents(session: AsyncSession, user: User) -> billing.Entitlements:
    return billing.entitlements(await billing.subscription_for(session, user))


def _own_jobs_only(ents: billing.Entitlements) -> None:
    billing.require_feature(ents, "own_jobs", "Your institute publishes the jobs for you: see Jobs")


async def _safety(session: AsyncSession, user: User, meters: tuple[str, ...], cap: int) -> None:
    """Abuse limit, whatever the plan: so many counted actions an hour."""
    count = (
        await session.execute(
            select(func.count()).where(
                UsageEvent.user_id == user.id,
                UsageEvent.meter.in_(meters),
                UsageEvent.created_at >= datetime.now(UTC) - timedelta(hours=1),
            )
        )
    ).scalar_one()
    if count >= cap:
        log.info("safety_limit", user_id=str(user.id), meters=meters, count=count)
        raise LimitReachedError(
            "That's a lot in one hour. Take a break and try again soon.",
            details={"meter": meters[0], "used": count, "limit": cap, "scope": "hour"},
        )


_WORD = re.compile(r"[a-z][a-z0-9+#.]{2,}")
_STOP = set(
    [
        "and",
        "the",
        "for",
        "with",
        "you",
        "your",
        "our",
        "are",
        "will",
        "this",
        "that",
        "from",
        "have",
        "has",
        "can",
        "who",
        "what",
        "all",
        "job",
        "role",
        "team",
        "work",
        "working",
        "years",
        "year",
        "experience",
        "strong",
        "good",
        "skills",
        "ability",
        "using",
        "use",
        "etc",
        "including",
        "other",
        "within",
        "across",
        "into",
        "about",
        "such",
        "well",
        "more",
        "must",
        "should",
        "would",
        "their",
        "they",
        "them",
        "his",
        "her",
        "per",
        "new",
        "not",
        "any",
        "may",
        "also",
        "based",
        "required",
        "preferred",
        "plus",
    ]
)


def _words(text: str) -> list[str]:
    return [w.strip(".") for w in _WORD.findall(text.lower()) if w.strip(".") not in _STOP]


# Calibrated on the dev catalogue (11 Dec 2026: a backend-engineer resume against 398 open
# openings): median share 0.067, top 10% from 0.133, best 0.23 (backend software jobs).
# A job description's top words include the company's own boilerplate, so shares are low.
FIT_MANY = 0.15  # about the top 10%
FIT_SOME = 0.08  # above the median


def fit_hint(resume_words: set[str], opening: Opening) -> Literal["many", "some", "few"] | None:
    """A keyword hint: how many of the opening's most frequent words the resume has.
    Not a score (no model reads it); labelled "Many / Some / Few of your skills"."""
    if not resume_words:
        return None
    counts = Counter(_words(f"{opening.title} {opening.title} {opening.description or ''}"))
    top = [w for w, _ in counts.most_common(30)]
    if len(top) < 5:
        return None
    share = sum(1 for w in top if w in resume_words) / len(top)
    return "many" if share >= FIT_MANY else "some" if share >= FIT_SOME else "few"


async def _resume_words(session: AsyncSession, storage: Storage, user: User) -> set[str]:
    if user.resume_document_id is None:
        return set()
    document = await session.get(Document, user.resume_document_id)
    if document is None:
        return set()
    return set(_words(await load_text(storage, document)))


# ---------------------------------------------------------------------- follows


async def follows(session: AsyncSession, user: User) -> Follows:
    ents = await _ents(session, user)
    _own_jobs_only(ents)
    week = datetime.now(UTC) - timedelta(days=7)
    rows = (
        await session.execute(
            select(OpeningCompany)
            .where(
                OpeningCompany.enabled.is_(True),
                OpeningCompany.source != openings_service.JSEARCH,
            )
            .order_by(OpeningCompany.name)
        )
    ).scalars()
    counts = {
        key: (int(total), int(fresher))
        for key, total, fresher in await session.execute(
            select(
                Opening.company_key,
                func.count(),
                func.count().filter(Opening.seniority.in_(FRESHER)),
            )
            .where(Opening.first_seen_at >= week, Opening.feed_key.is_(None))
            .group_by(Opening.company_key)
        )
    }
    followed = await _followed(session, user)
    choices = [
        CompanyChoice(
            key=c.key,
            name=c.name,
            sector=c.sector,
            new_this_week=counts.get(c.key, (0, 0))[0],
            fresher_this_week=counts.get(c.key, (0, 0))[1],
            followed=c.key in followed,
        )
        for c in rows
    ]
    choices.sort(key=lambda c: (-c.fresher_this_week, -c.new_this_week, c.name))
    limit = None if ents.has("feed_all_companies") else ents.limit("follows")
    next_change = None
    if limit is not None and user.follows_changed_at is not None:
        due = user.follows_changed_at + FOLLOW_CHANGE_EVERY
        next_change = due if due > datetime.now(UTC) else None
    return Follows(
        companies=choices, followed=sorted(followed), limit=limit, next_change_at=next_change
    )


async def _followed(session: AsyncSession, user: User) -> set[str]:
    return set(
        (
            await session.execute(
                select(FollowedCompany.company_key).where(FollowedCompany.user_id == user.id)
            )
        ).scalars()
    )


async def set_follows(session: AsyncSession, user: User, keys: list[str]) -> Follows:
    """Replace the followed companies. Free: at most `follows`, changed once a week (the
    first choice is free)."""
    ents = await _ents(session, user)
    _own_jobs_only(ents)
    wanted = list(dict.fromkeys(k.strip() for k in keys if k.strip()))
    known = set(
        (
            await session.execute(select(OpeningCompany.key).where(OpeningCompany.key.in_(wanted)))
        ).scalars()
    )
    unknown = [k for k in wanted if k not in known]
    if unknown:
        raise ValidationFailedError(f"Unknown companies: {', '.join(unknown[:5])}")
    limited = not ents.has("feed_all_companies")
    cap = ents.limit("follows") if limited else None
    if cap is not None and len(wanted) > cap:
        raise LimitReachedError(
            f"Follow up to {cap} companies on your plan",
            details={"meter": "follows", "used": len(wanted), "limit": cap, "scope": "plan"},
        )
    current = await _followed(session, user)
    account = await session.get(User, user.id)
    assert account is not None  # noqa: S101 - the signed-in user
    now = datetime.now(UTC)
    if limited and current and set(wanted) != current and account.follows_changed_at:
        due = account.follows_changed_at + FOLLOW_CHANGE_EVERY
        if due > now:
            raise LimitReachedError(
                "On Free you can change your companies once a week",
                details={
                    "meter": "follows",
                    "used": len(current),
                    "limit": cap,
                    "resets_at": due.isoformat(),
                    "scope": "week",
                },
            )
    if set(wanted) != current:
        await session.execute(delete(FollowedCompany).where(FollowedCompany.user_id == user.id))
        if wanted:
            await session.execute(
                insert(FollowedCompany).values(
                    [{"user_id": user.id, "company_key": k} for k in wanted]
                )
            )
        account.follows_changed_at = now
        user.follows_changed_at = now
        log.info("follows_changed", user_id=str(user.id), count=len(wanted))
    await session.commit()
    return await follows(session, user)


# ---------------------------------------------------------------------- feed


async def feed(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    user: User,
    *,
    track: str | None = None,
    q: str | None = None,
    limit: int = 100,
) -> Feed:
    """Openings for this student. Free: followed companies + the platform's Open Search
    feed, each shown 24 h after we found it (at once when it closes within 2 days).
    Paid: every company, as soon as found."""
    ents = await _ents(session, user)
    _own_jobs_only(ents)
    now = datetime.now(UTC)
    all_companies = ents.has("feed_all_companies")
    delay = 0 if all_companies else (ents.limit("feed_delay_hours") or 0)
    followed = await _followed(session, user)
    stmt = select(Opening).where(
        Opening.closed_at.is_(None),
        or_(Opening.closes_at.is_(None), Opening.closes_at > now),
    )
    if not all_companies:
        stmt = stmt.where(
            or_(Opening.company_key.in_(followed or {""}), Opening.feed_key.is_not(None))
        )
    if delay:
        stmt = stmt.where(
            or_(
                Opening.first_seen_at <= now - timedelta(hours=delay),
                Opening.closes_at <= now + CLOSING_SOON,
            )
        )
    if track:
        stmt = stmt.where(Opening.tracks.contains([track]))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Opening.title.ilike(like), Opening.company.ilike(like)))
    rows = list(
        (await session.execute(stmt.order_by(Opening.posted_at.desc()).limit(limit))).scalars()
    )
    return Feed(
        openings=await _feed_items(session, storage, settings, user, rows),
        delayed_hours=delay,
        all_companies=all_companies,
        followed=len(followed),
    )


async def _feed_items(
    session: AsyncSession, storage: Storage, settings: Settings, user: User, rows: list[Opening]
) -> list[FeedOpening]:
    roles = openings_service.load_config(settings).roles
    words = await _resume_words(session, storage, user)
    added = dict(
        (
            await session.execute(
                select(Job.opening_id, Job.id).where(
                    Job.owner_id == user.id, Job.opening_id.in_([o.id for o in rows])
                )
            )
        ).all()
    )
    return [
        FeedOpening(
            **openings_service._board_item(o, roles),
            fit=fit_hint(words, o),
            added_job_id=added.get(o.id),
            from_open_search=o.feed_key is not None,
        )
        for o in rows
    ]


# ---------------------------------------------------------------------- adding a job


async def add_job(
    session: AsyncSession, storage: Storage, settings: Settings, user: User, body: AddJobInput
) -> TrackedJobDetail:
    """Add a job to My jobs: its JD is read, the resume matched, prep and practice made.
    Counts one "job added" (none if it is already there)."""
    ents = await _ents(session, user)
    _own_jobs_only(ents)
    billing.require_verified(user, settings.email_verification_required)
    await controls.require_off(session, "pause_scoring")
    await _safety(session, user, ("job_added", "recheck"), settings.safety_jobs_per_hour)
    document = await _chosen_resume(session, user, body.resume_id)
    header = "\n".join(x for x in (body.title, body.company) if x and x.strip())
    pasted = f"{header}\n\n{body.description}" if header else (body.description or "")
    await _room_for_new_job(session, user, body.opening_id, None if body.opening_id else pasted)
    videos = ents.has("prep_videos")
    if body.opening_id is not None:
        opening = await session.get(Opening, body.opening_id)
        if opening is None:
            raise NotFoundError("Opening not found")
        if openings_service.closed_reason(opening) is not None:
            raise OpeningClosedError("This job no longer takes applications")
        job = await openings_service.create_job(
            session, storage, settings, user, body.opening_id, student=True, prep_videos=videos
        )
    else:
        text = " ".join((body.description or "").split())
        if len(text) < MIN_JD_CHARS:
            raise ValidationFailedError(
                "Paste the whole job description (at least a few sentences)"
            )
        job = await job_service.create_job(
            session,
            storage,
            settings,
            user,
            pasted,
            student=True,
            prep_videos=videos,
        )
        job = await job_service.get_owned_job(session, user, job.id)
        if body.company and not job.company:
            job.company = body.company.strip()
        if body.title and job.status != "ready":
            job.title = body.title.strip()
    await _apply(session, storage, settings, user, job, document)
    return await tracked_one(session, settings, user, job.id, storage)


async def _room_for_new_job(
    session: AsyncSession, user: User, opening_id: UUID | None, pasted: str | None
) -> None:
    """Refuse before anything is made: a new job is read by the model as soon as it is
    created, so the limit is checked first (the count itself is taken in `_apply`). An
    opening already in My jobs is not new."""
    if opening_id is not None:
        have = (
            await session.execute(
                select(Job.id).where(Job.owner_id == user.id, Job.opening_id == opening_id)
            )
        ).first()
        if have is not None:
            return
    if pasted is not None:  # the same text again finds the same document (ingest_text)
        sha = hashlib.sha256(normalize_text(pasted).encode("utf-8")).hexdigest()
        have = (
            await session.execute(
                select(Job.id)
                .join(Document, Document.id == Job.jd_document_id)
                .where(Job.owner_id == user.id, Document.kind == "jd", Document.sha256 == sha)
            )
        ).first()
        if have is not None:
            return
    await billing.ensure_room(
        session,
        await billing.subscription_for(session, user),
        meter="job_added",
        ref="job:new",
        message="You've added this month's jobs",
    )


async def _chosen_resume(session: AsyncSession, user: User, resume_id: UUID | None) -> Document:
    if resume_id is not None:
        entry = (
            await session.execute(
                select(Document)
                .join(CandidateResume, CandidateResume.document_id == Document.id)
                .where(CandidateResume.id == resume_id, CandidateResume.user_id == user.id)
            )
        ).scalar_one_or_none()
        if entry is None:
            raise NotFoundError("Resume not found")
        return entry
    document = (
        await session.get(Document, user.resume_document_id) if user.resume_document_id else None
    )
    if document is None:
        raise applicant_service.ResumeMissingError("Upload your resume first")
    return document


async def _apply(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    user: User,
    job: Job,
    document: Document,
) -> None:
    """The student's application on their own job: candidate, queued score, prep access,
    and the count, in one transaction."""
    job_id, document_id = job.id, document.id
    candidate = await candidate_service.upsert_candidate(session, storage, user, document)
    candidate.user_id, candidate.name = user.id, user.name
    candidate_id = candidate.id
    existing = (
        await session.execute(
            select(JobCandidate)
            .join(Candidate, Candidate.id == JobCandidate.candidate_id)
            .where(JobCandidate.job_id == job_id, Candidate.user_id == user.id)
        )
    ).scalar_one_or_none()
    if existing is None:
        await session.execute(
            insert(JobCandidate)
            .values(
                job_id=job_id,
                candidate_id=candidate_id,
                status="queued",
                source="applied",
                tracker_status="saved",
                tracker_updated_at=func.now(),
            )
            .on_conflict_do_nothing(constraint="uq_job_candidates_job_id_candidate_id")
        )
        jc_id = (
            await session.execute(
                select(JobCandidate.id).where(
                    JobCandidate.job_id == job_id, JobCandidate.candidate_id == candidate_id
                )
            )
        ).scalar_one()
        queued = True
    elif existing.candidate_id == candidate_id:
        jc_id, queued = existing.id, existing.status == "failed"
        if queued:
            await applicant_service._requeue(session, jc_id, candidate_id)
    else:  # another resume: the same application, checked again
        jc_id, queued = existing.id, True
        await applicant_service._requeue(session, jc_id, candidate_id)
    if queued:
        await applicant_service.meter_application(session, user, job_id, document_id, jc_id)
    if (
        await session.execute(select(PrepInvite.id).where(PrepInvite.job_candidate_id == jc_id))
    ).first() is None:
        session.add(
            PrepInvite(
                job_candidate_id=jc_id,
                token_hash=token_hash(new_session_token()),  # never shown: account access
                expires_at=datetime.now(UTC) + timedelta(days=settings.prep_invite_days),
            )
        )
    await session.commit()
    log.info("student_job_added", job_id=str(job_id), job_candidate_id=str(jc_id), queued=queued)


async def recheck(
    session: AsyncSession,
    storage: Storage,
    settings: Settings,
    user: User,
    job_id: UUID,
    resume_id: UUID | None,
) -> TrackedJobDetail:
    """Check an added job again (another resume, or after a failure): a re-check, at most
    `rechecks_per_job` per job."""
    ents = await _ents(session, user)
    _own_jobs_only(ents)
    billing.require_verified(user, settings.email_verification_required)
    await controls.require_off(session, "pause_scoring")
    job = await _own_job(session, user, job_id)
    await _apply(
        session, storage, settings, user, job, await _chosen_resume(session, user, resume_id)
    )
    return await tracked_one(session, settings, user, job_id, storage)


async def _own_job(session: AsyncSession, user: User, job_id: UUID) -> Job:
    job = await session.get(Job, job_id)
    if job is None or job.owner_id != user.id:
        raise NotFoundError("Job not found")
    return job


async def remove_job(session: AsyncSession, user: User, job_id: UUID) -> None:
    """Take a job off My jobs (what it counted stays counted)."""
    job = await _own_job(session, user, job_id)
    await session.delete(job)
    await session.commit()
    log.info("student_job_removed", job_id=str(job_id))


# ---------------------------------------------------------------------- tracked jobs


def _tracked_query(user: User) -> Any:
    return (
        select(JobCandidate, Job, Candidate, ScoringRun, Opening)
        .join(Candidate, Candidate.id == JobCandidate.candidate_id)
        .join(Job, Job.id == JobCandidate.job_id)
        .outerjoin(ScoringRun, ScoringRun.id == JobCandidate.run_id)
        .outerjoin(Opening, Opening.id == Job.opening_id)
        .where(Candidate.user_id == user.id, Job.owner_id == user.id)
        .order_by(JobCandidate.created_at.desc())
    )


async def readiness_for(
    session: AsyncSession, rows: list[tuple[JobCandidate, Job, ScoringRun | None]]
) -> dict[UUID, Readiness]:
    """Ready / Almost / Not yet per application, with the next step. Uses only stored
    data: the score, a prep visit, practice ticks."""
    ids = [jc.id for jc, _, _ in rows]
    if not ids:
        return {}
    visited = set(
        (
            await session.execute(
                select(PrepVisit.job_candidate_id).where(PrepVisit.job_candidate_id.in_(ids))
            )
        ).scalars()
    )
    practised = await practice_service.practised_counts(session, ids)
    totals = await practice_service.totals_for(session, ids)
    out: dict[UUID, Readiness] = {}
    for jc, job, run in rows:
        scored = run is not None and jc.status == "scored" and run.score is not None
        score = float(run.score) if scored and run is not None and run.score is not None else 0
        total = totals.get(jc.id, 0)
        done = min(practised.get(jc.id, 0), total)
        practice_ok = total > 0 and done * 2 >= total
        opened = jc.id in visited
        good = scored and score >= READY_SCORE
        met = sum((good, opened, practice_ok))
        if not scored:
            step = (
                "Your match is being checked"
                if jc.status in ("queued", "scoring")
                else ("Check your match")
            )
        elif not opened:
            step = "Open the prep for this company"
        elif not practice_ok:
            step = f"Practise the questions ({done} of {total} done)"
        elif not good:
            step = "Work on the gaps in your match"
        else:
            step = "Apply" if not job.opening_id else "Apply before it closes"
        out[jc.id] = Readiness(
            level="ready" if met == 3 else "almost" if met == 2 else "not_yet",
            next_step=step,
            matched=scored,
            prep_opened=opened,
            practised=done,
            practice_total=total,
        )
    return out


def _tracked(row: Any, ready: Readiness) -> TrackedJob:
    jc, job, _, _, opening = row
    brief: MatchBrief = applicant_service._brief(row[:4])
    return TrackedJob(
        job_id=job.id,
        title=job.title,
        company=job.company,
        opening_id=job.opening_id,
        url=opening.url if opening else None,
        closes_at=opening.closes_at if opening else None,
        source="opening" if job.opening_id else "pasted",
        job_status=job.status,
        match=brief,
        tracker_status=jc.tracker_status,
        readiness=ready,
        added_at=jc.created_at,
    )


async def tracked(session: AsyncSession, settings: Settings, user: User) -> TrackedJobs:
    rows = (await session.execute(_tracked_query(user))).all()
    ready = await readiness_for(session, [(r[0], r[1], r[3]) for r in rows])
    return TrackedJobs(
        jobs=[_tracked(r, ready[r[0].id]) for r in rows],
        has_resume=user.resume_document_id is not None,
    )


async def tracked_one(
    session: AsyncSession,
    settings: Settings,
    user: User,
    job_id: UUID,
    storage: Storage | None = None,
) -> TrackedJobDetail:
    row = (await session.execute(_tracked_query(user).where(Job.id == job_id))).first()
    if row is None:
        raise NotFoundError("Job not found")
    ready = (await readiness_for(session, [(row[0], row[1], row[3])]))[row[0].id]
    base = _tracked(row, ready)
    opening = row[4]
    description = opening.description if opening else None
    if description is None and storage is not None:
        jd = await session.get(Document, row[1].jd_document_id)
        description = await load_text(storage, jd) if jd is not None else None
    return TrackedJobDetail(
        **base.model_dump(),
        description=description,
        match_detail=await applicant_service._match_view(session, user, row[:4]),
        prep_available=True,
    )


async def own_application(
    session: AsyncSession, user: User, job_id: UUID
) -> tuple[PrepInvite | None, JobCandidate, Job]:
    """For prep and practice on an added job (the same portal as published jobs)."""
    row = (await session.execute(_tracked_query(user).where(Job.id == job_id))).first()
    if row is None:
        raise NotFoundError("Job not found")
    invite = (
        await session.execute(select(PrepInvite).where(PrepInvite.job_candidate_id == row[0].id))
    ).scalar_one_or_none()
    return invite, row[0], row[1]


async def set_tracker(
    session: AsyncSession, user: User, job_candidate: JobCandidate, status: str | None
) -> None:
    job_candidate.tracker_status = status
    job_candidate.tracker_updated_at = datetime.now(UTC)
    await session.commit()
    log.info("tracker_set", job_candidate_id=str(job_candidate.id), status=status)


async def application_for_opening(
    session: AsyncSession, user: User, opening_id: UUID
) -> JobCandidate:
    """A published job's application (for its tracker)."""
    _, jc, _ = await applicant_service._prep_application(session, user, opening_id)
    return jc


# ---------------------------------------------------------------------- Open Search


class OpenSearchUnavailableError(AppError):
    code = "OPEN_SEARCH_UNAVAILABLE"
    http_status = 503


def clean_query(query: str) -> str:
    return " ".join(query.lower().split())


async def open_search(
    session: AsyncSession,
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: Storage,
    settings: Settings,
    user: User,
    query: str,
    http: httpx.AsyncClient | None = None,
) -> OpenSearchResult:
    """The student's own job-board search: one page (up to 10 jobs), stored in the shared
    catalogue under their employers. A search anyone ran in the last
    `jsearch_cache_hours` is free; otherwise it counts one "open_search" and one credit
    from the students' pool. The query stays private to the student."""
    ents = await _ents(session, user)
    _own_jobs_only(ents)
    billing.require_feature(ents, "student_open_search", "Open Search is on Standard")
    billing.require_verified(user, settings.email_verification_required)
    await controls.require_off(session, "pause_open_search")
    await _safety(session, user, ("open_search",), settings.safety_searches_per_hour)
    query = clean_query(query)
    started = time.perf_counter()
    cfg = openings_service.load_config(settings)
    row = await global_search_service.feed_row(session, settings)
    company = global_search_service.feed_company(row)
    client = http or openings_service.make_http(settings)
    feed = jsearch_service.JSearchFeed(
        settings, sessionmaker, client, pool=jsearch_service.STUDENT_POOL
    )
    try:
        cached = await feed.is_cached(company, cfg.companies.region, query)
        search = StudentSearch(user_id=user.id, query=query, cached=cached, status="calling")
        session.add(search)
        await session.flush()
        sub = await billing.subscription_for(session, user)
        ref = f"search:{search.id}"
        # Kept as plain values for the error path (a rollback expires loaded objects).
        search_id, sub_id, user_id = search.id, (sub.id if sub else None), user.id
        if not cached:
            await billing.hold(
                session,
                sub,
                meter="open_search",
                ref=ref,
                user_id=user.id,
                message="You've used this month's Open Search searches",
            )
        await session.commit()  # the hold is kept; nothing is held during the call
        now = datetime.now(UTC)
        window = sources.Window(
            now=now,
            since=now - timedelta(days=settings.openings_max_age_days),
            cap=settings.openings_max_per_company,
            region=cfg.companies.region,
        )
        try:
            found = await feed.fetch(
                company,
                cfg.companies.region,
                since=window.since,
                trigger="student",
                queries=(query,),
                pages=1,
            )
        except (jsearch_service.FeedSkippedError, sources.SourceError) as error:
            await _finish_search(session, search, sub, ref, status=error.code, credits=0)
            log.warning("student_search_failed", user_id=str(user.id), code=error.code)
            raise OpenSearchUnavailableError(
                "Open Search can't search right now. Try again later.",
                details={"reason": error.code},
            ) from error
        except Exception:
            await _search_crashed(session, search_id, sub_id, ref, user_id)
            raise
    finally:
        if http is None:
            await client.aclose()
    # A job from a company whose careers site we read is left out (as for the feed).
    careers = {
        slug(name)
        for name in (
            await session.execute(
                select(OpeningCompany.name).where(
                    OpeningCompany.enabled.is_(True),
                    OpeningCompany.source != openings_service.JSEARCH,
                )
            )
        ).scalars()
    }
    kept = [p for p in found.postings if slug(p.employer or "") not in careers]
    fetched = sources.Fetched(kept, found.calls, False, found.notes)
    try:
        await openings_service.store(session, company, fetched, cfg.roles, window)
        await session.commit()
    except Exception:
        await _search_crashed(session, search_id, sub_id, ref, user_id)
        raise
    credits = int(found.notes.get("credits") or 0)
    rows = list(
        (
            await session.execute(
                select(Opening)
                .where(
                    Opening.source == openings_service.JSEARCH,
                    Opening.external_id.in_([p.external_id for p in kept] or [""]),
                )
                .order_by(Opening.posted_at.desc())
            )
        ).scalars()
    )
    stored = await session.get(StudentSearch, search.id)
    assert stored is not None  # noqa: S101 - just made
    search = stored
    search.opening_ids = [str(o.id) for o in rows]
    await _finish_search(
        session,
        search,
        sub,
        ref,
        status="ok",
        credits=credits,
        duration_ms=elapsed_ms(started),
        cached=cached or credits == 0,
    )
    log.info(
        "student_search", user_id=str(user.id), cached=cached, credits=credits, found=len(rows)
    )
    return OpenSearchResult(
        query=query,
        cached=cached or credits == 0,
        credits=credits,
        openings=await _feed_items(session, storage, settings, user, rows),
    )


async def _search_crashed(
    session: AsyncSession, search_id: UUID, sub_id: UUID | None, ref: str, user_id: UUID
) -> None:
    """A bug on our side: the student's search is given back, and the row says so. Takes
    ids, not objects: the rollback expires every loaded object."""
    await session.rollback()
    search = await session.get(StudentSearch, search_id)
    if search is not None:
        search.status, search.credits = "error", 0
    if sub_id is not None:
        await billing.settle_ref(session, sub_id, "open_search", ref, ok=False, note="error")
    await session.commit()
    log.exception("student_search_crashed", user_id=str(user_id))


async def _finish_search(
    session: AsyncSession,
    search: StudentSearch,
    sub: Any,
    ref: str,
    *,
    status: str,
    credits: int,
    duration_ms: int = 0,
    cached: bool | None = None,
) -> None:
    search.status, search.credits, search.duration_ms = status, credits, duration_ms
    if cached is not None:
        search.cached = cached
    if sub is not None:
        # Charged when it cost a credit; refunded when it failed or came from the cache.
        await billing.settle_ref(
            session,
            sub.id,
            "open_search",
            ref,
            ok=credits > 0 and status == "ok",
            note=None if status == "ok" and credits else ("cached" if status == "ok" else status),
        )
    await session.commit()


async def my_searches(session: AsyncSession, user: User, limit: int = 10) -> list[StudentSearch]:
    return list(
        (
            await session.execute(
                select(StudentSearch)
                .where(StudentSearch.user_id == user.id)
                .order_by(StudentSearch.created_at.desc())
                .limit(limit)
            )
        ).scalars()
    )


# ---------------------------------------------------------------------- gaps


_GAP_OUTCOMES = ("Fail", "Unknown")  # the resume doesn't show it


async def gaps(session: AsyncSession, user: User) -> Gaps:
    """Requirements the student's resume doesn't show, across every job they checked
    (their own and published ones), by how many jobs ask for each. No model call: sums of
    stored results."""
    ents = await _ents(session, user)
    rows = (
        await session.execute(
            select(CriterionEvaluation.criterion_key, ScoringRun.rubric_id, Job.id, Job.title)
            .join(ScoringRun, ScoringRun.id == CriterionEvaluation.run_id)
            .join(JobCandidate, JobCandidate.run_id == ScoringRun.id)
            .join(Candidate, Candidate.id == JobCandidate.candidate_id)
            .join(Job, Job.id == JobCandidate.job_id)
            .where(
                Candidate.user_id == user.id,
                JobCandidate.status == "scored",
                CriterionEvaluation.outcome.in_(_GAP_OUTCOMES),
            )
        )
    ).all()
    jobs_checked = int(
        (
            await session.execute(
                select(func.count(func.distinct(JobCandidate.job_id)))
                .join(Candidate, Candidate.id == JobCandidate.candidate_id)
                .where(Candidate.user_id == user.id, JobCandidate.status == "scored")
            )
        ).scalar_one()
    )
    rubric_ids = {r[1] for r in rows if r[1] is not None}
    names: dict[tuple[UUID | None, str], str] = {}
    for rubric in (
        await session.execute(select(Rubric).where(Rubric.id.in_(list(rubric_ids))))
    ).scalars():
        for c in rubric.criteria or []:
            key = str(c.get("key"))
            names[(rubric.id, key)] = str(c.get("name") or key)
    by_name: dict[str, dict[UUID, str]] = defaultdict(dict)
    shown: dict[str, str] = {}
    for key, rubric_id, job_id, title in rows:
        name = names.get((rubric_id, key), key)
        norm = " ".join(name.lower().split())
        shown.setdefault(norm, name)
        by_name[norm][job_id] = title
    found = sorted(
        (
            Gap(requirement=shown[n], jobs=len(js), job_titles=sorted(set(js.values()))[:5])
            for n, js in by_name.items()
        ),
        key=lambda g: (-g.jobs, g.requirement.lower()),
    )
    if ents.has("all_gaps"):
        return Gaps(gaps=found, jobs_checked=jobs_checked, locked=0)
    return Gaps(gaps=found[:1], jobs_checked=jobs_checked, locked=max(0, len(found) - 1))


# ---------------------------------------------------------------------- prep and practice
# on an added job: the same portal and practice as a published job, cut by the plan.


async def own_prep(session: AsyncSession, user: User, job_id: UUID) -> PortalView:
    _, jc, job = await own_application(session, user, job_id)
    view = await engagement_service.application_portal(session, jc, job)
    return await plan_view_service.cut_portal(session, user, view)


async def own_prep_events(
    session: AsyncSession, user: User, job_id: UUID, report: PortalReport, agent: str | None
) -> None:
    invite, jc, job = await own_application(session, user, job_id)
    await engagement_service.record_for(session, invite, jc, job, report, agent)


async def own_prep_flag(session: AsyncSession, user: User, job_id: UUID, body: ItemFlag) -> None:
    _, jc, job = await own_application(session, user, job_id)
    await engagement_service.flag_for(session, jc, job, body)


async def own_practice(session: AsyncSession, user: User, job_id: UUID) -> PracticeView:
    _, jc, job = await own_application(session, user, job_id)
    view = await practice_service.candidate_view(session, jc, job)
    return await plan_view_service.cut_practice(session, user, view)


async def save_own_practice(
    session: AsyncSession, user: User, job_id: UUID, key: str, body: PracticeUpdate
) -> PracticeView:
    _, jc, job = await own_application(session, user, job_id)
    full = await practice_service.candidate_view(session, jc, job)
    await plan_view_service.check_practice_write(session, user, full, key, body)
    view = await practice_service.save(session, jc, job, key, body)
    return await plan_view_service.cut_practice(session, user, view)
