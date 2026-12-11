"""Team analytics (docs/adr/0015): actions first, then the numbers behind them.

Team-wide on purpose: the placement / hiring team works as one (recruiters see what admins
see), so every job with candidates and every candidate account is included. Acting on a
job (approving its prep, retrying a check) stays with its owner: rows say `mine` and the
owner's name.

Small by design (a team's jobs and a batch of candidates): a handful of grouped queries,
then Python.
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import NotFoundError
from app.db.models import (
    Candidate,
    CandidateResume,
    Document,
    Job,
    JobCandidate,
    PrepFetch,
    PrepReport,
    Program,
    ScoringRun,
    User,
)
from app.schemas.analytics import (
    ActionItem,
    CandidateApplication,
    CandidateProfile,
    CandidateRow,
    JobAnalytics,
    JobApplicant,
    JobRow,
    PrepState,
    ProfileResume,
    ProgramRow,
    TeamAnalytics,
    TeamTotals,
)
from app.schemas.engagement import EngagementBrief
from app.services import engagement_service, prep_service, tenancy
from app.services.run_view import display_verdict, whole_score

GOOD = ("Strong fit", "Possible fit")
ACTIVE_DAYS = 7
NAMES_SHOWN = 4
_TONE_ORDER = {"urgent": 0, "attention": 1, "info": 2}


def _avg(scores: list[Decimal]) -> str | None:
    if not scores:
        return None
    mean = sum(scores, Decimal(0)) / len(scores)
    return str(int(mean.quantize(Decimal(1), rounding=ROUND_HALF_UP)))


def _action(
    kind: Any,
    tone: Any,
    title: str,
    detail: str,
    count: int,
    people: list[str],
    job: Job,
    mine: bool,
    owners: dict[UUID, str],
) -> ActionItem:
    return ActionItem(
        kind=kind,
        tone=tone,
        title=title,
        detail=detail,
        count=count,
        job_id=job.id,
        job_title=job.title,
        mine=mine,
        owner=owners[job.id],
        people=people[:NAMES_SHOWN],
    )


def _engaged(b: EngagementBrief) -> bool:
    return bool(b.videos_watched or b.articles_opened)


async def _prep_states(session: AsyncSession, jobs: list[Job]) -> dict[UUID, PrepState]:
    ids = [j.id for j in jobs]
    ready = set(
        (
            await session.execute(
                select(PrepFetch.job_id)
                .where(
                    PrepFetch.job_id.in_(ids),
                    PrepFetch.job_candidate_id.is_(None),
                    PrepFetch.status == "ready",
                )
                .distinct()
            )
        ).scalars()
    )
    out: dict[UUID, PrepState] = {}
    for job in jobs:
        if not job.prep_shown:
            out[job.id] = "off"
        elif job.id not in ready:
            out[job.id] = "not_ready"
        elif job.prep_review_required and job.prep_approved_fetch_id is None:
            out[job.id] = "needs_approval"
        else:
            out[job.id] = "shared"
    return out


async def _open_reports(
    session: AsyncSession, jobs: list[Job], organization_id: UUID | None
) -> dict[UUID, int]:
    """Reported items the team hasn't hidden or blocked yet."""
    blocked = await prep_service.blocked_urls(session, organization_id)
    out: dict[UUID, int] = {}
    for job in jobs:
        hidden = await prep_service.hidden_urls(session, job.id)
        urls = set(
            (
                await session.execute(
                    select(PrepReport.url).where(PrepReport.job_id == job.id).distinct()
                )
            ).scalars()
        )
        out[job.id] = len(urls - hidden - blocked)
    return out


def _verdict(run: ScoringRun | None, status: str) -> tuple[Decimal | None, str | None]:
    if run is None or status != "scored" or run.score is None:
        return None, None
    return run.score, display_verdict((run.breakdown or {}).get("verdict"), run.score)


NO_PROGRAM = "No programme"


def _job_row(
    job: Job,
    owner: str,
    mine: bool,
    rows: list[Any],
    briefs: dict[UUID, EngagementBrief],
    state: PrepState,
    open_reports: int,
) -> JobRow:
    """The job's line: every candidate on it, scores, and prep use. rows: (jc, cand, run)."""
    scores: list[Decimal] = []
    good = opened = engaged = applied = 0
    for jc, _, run in rows:
        score, verdict = _verdict(run, jc.status)
        b = briefs[jc.id]
        applied += jc.source == "applied"
        opened += b.opened_at is not None
        engaged += _engaged(b)
        if score is not None:
            scores.append(score)
        good += verdict in GOOD
    return JobRow(
        job_id=job.id,
        title=job.title,
        company=job.company or None,
        owner=owner,
        mine=mine,
        candidates=len(rows),
        applied=applied,
        scored=len(scores),
        avg_score=_avg(scores),
        best_score=whole_score(max(scores)) if scores else None,
        good_fits=good,
        prep_state=state,
        opened=opened,
        engaged=engaged,
        open_reports=open_reports,
    )


class _Tally:
    """One programme's numbers, added up application by application."""

    def __init__(self) -> None:
        self.students: set[UUID] = set()
        self.applications = 0
        self.scores: list[Decimal] = []
        self.good = self.opened = self.engaged = self.seconds = 0

    def add(
        self, user_id: UUID, score: Decimal | None, verdict: str | None, b: EngagementBrief
    ) -> None:
        self.students.add(user_id)
        self.applications += 1
        if score is not None:
            self.scores.append(score)
        self.good += verdict in GOOD
        self.opened += b.opened_at is not None
        self.engaged += _engaged(b)
        self.seconds += b.active_seconds

    def row(self, program_id: UUID | None, name: str, students: int | None = None) -> ProgramRow:
        return ProgramRow(
            program_id=program_id,
            name=name,
            students=len(self.students) if students is None else students,
            applications=self.applications,
            scored=len(self.scores),
            avg_score=_avg(self.scores),
            good_fits=self.good,
            opened=self.opened,
            engaged=self.engaged,
            active_seconds=self.seconds,
        )


def _by_engagement(rows: list[ProgramRow]) -> list[ProgramRow]:
    """Most engaged first (share of applications with prep opened, then time); the
    group without a programme last."""
    return sorted(
        rows,
        key=lambda r: (
            r.program_id is None,
            -(r.opened / r.applications if r.applications else 0),
            -r.active_seconds,
            r.name.lower(),
        ),
    )


async def overview(session: AsyncSession, viewer: User) -> TeamAnalytics:
    owner = aliased(User)
    jobs_rows = (
        await session.execute(
            select(Job, owner.name)
            .join(owner, owner.id == Job.owner_id)
            .where(select(JobCandidate.id).where(JobCandidate.job_id == Job.id).exists())
            .where(Job.owner_id.in_(tenancy.staff_ids(viewer.organization_id)))
            .order_by(Job.created_at.desc())
        )
    ).all()
    jobs = [j for j, _ in jobs_rows]
    owners = {j.id: name for j, name in jobs_rows}
    apps = (
        await session.execute(
            select(JobCandidate, Candidate, ScoringRun)
            .join(Candidate, Candidate.id == JobCandidate.candidate_id)
            .outerjoin(ScoringRun, ScoringRun.id == JobCandidate.run_id)
            .where(JobCandidate.job_id.in_([j.id for j in jobs]))
        )
    ).all()
    briefs = await engagement_service.briefs(session, [jc.id for jc, _, _ in apps])
    states = await _prep_states(session, jobs)
    reports = await _open_reports(session, jobs, viewer.organization_id)

    by_job: dict[UUID, list[Any]] = defaultdict(list)
    for row in apps:
        by_job[row[0].job_id].append(row)

    job_rows: list[JobRow] = []
    actions: list[ActionItem] = []
    for job in jobs:
        rows = by_job[job.id]
        mine = job.owner_id == viewer.id
        failed, quiet, waiting = [], [], []
        applied = invited = 0
        for jc, cand, run in rows:
            _, verdict = _verdict(run, jc.status)
            b = briefs[jc.id]
            applied += jc.source == "applied"
            invited += b.invited
            if b.invited:
                waiting.append(cand.name)
            if verdict in GOOD and b.invited and not b.visits:
                quiet.append(cand.name)
            if jc.status == "failed":
                failed.append(cand.name)
        state = states[job.id]
        job_rows.append(_job_row(job, owners[job.id], mine, rows, briefs, state, reports[job.id]))

        def act(
            kind: Any,
            tone: Any,
            title: str,
            detail: str,
            people: list[str],
            n: int,
            job: Job = job,
            mine: bool = mine,
        ) -> None:
            actions.append(_action(kind, tone, title, detail, n, people, job, mine, owners))

        if state == "needs_approval" and invited:
            act(
                "approve_prep",
                "urgent",
                "Approve prep",
                f"{invited} waiting",
                waiting,
                invited,
            )
        if reports[job.id]:
            n = reports[job.id]
            act(
                "review_reports",
                "attention",
                f"{n} reported item{'s' if n != 1 else ''}",
                "Hide or block it, or leave it.",
                [],
                n,
            )
        if quiet and state == "shared":
            act(
                "nudge_prep",
                "attention",
                f"{len(quiet)} good match{'es' if len(quiet) != 1 else ''} "
                f"{'haven' if len(quiet) != 1 else 'hasn'}'t opened prep",
                "Worth a reminder.",
                quiet,
                len(quiet),
            )
        if failed:
            act(
                "retry_checks",
                "attention",
                f"{len(failed)} check{'s' if len(failed) != 1 else ''} failed",
                "Retry from the candidate list.",
                failed,
                len(failed),
            )
        if state == "off" and applied:
            act(
                "prep_off",
                "info",
                "Prep is off",
                f"{applied} applied and see no prep.",
                [],
                applied,
            )

    # ---------------------------------------------------------------- candidate accounts
    accounts = list(
        (
            await session.execute(
                select(User)
                .where(
                    User.role == "candidate",
                    tenancy.same_org(User.organization_id, viewer.organization_id),
                )
                .order_by(User.created_at.desc())
            )
        ).scalars()
    )
    resume_counts = dict(
        (
            await session.execute(
                select(CandidateResume.user_id, func.count()).group_by(CandidateResume.user_id)
            )
        ).all()
    )
    titles = {j.id: j.title for j in jobs}
    per_user: dict[UUID, list[Any]] = defaultdict(list)
    for jc, cand, run in apps:
        if cand.user_id is not None and jc.source == "applied":
            per_user[cand.user_id].append((jc, run))
    since = datetime.now(UTC) - timedelta(days=ACTIVE_DAYS)
    cand_rows: list[CandidateRow] = []
    no_resume: list[str] = []
    all_scores: list[Decimal] = []
    good_total = strong_total = scored_total = opened_total = engaged_total = active = 0
    for u in accounts:
        mine_apps = per_user.get(u.id, [])
        best: tuple[Decimal, str | None, str] | None = None
        scored = 0
        visits = seconds = videos = articles = 0
        last: datetime | None = None
        for jc, run in mine_apps:
            score, verdict = _verdict(run, jc.status)
            b = briefs[jc.id]
            visits += b.visits
            seconds += b.active_seconds
            videos += b.videos_watched
            articles += b.articles_opened
            if b.last_active_at and (last is None or b.last_active_at > last):
                last = b.last_active_at
            opened_total += b.opened_at is not None
            engaged_total += _engaged(b)
            if score is not None:
                scored += 1
                all_scores.append(score)
                good_total += verdict in GOOD
                strong_total += verdict == "Strong fit"
                if best is None or score > best[0]:
                    best = (score, verdict, titles[jc.job_id])
        scored_total += scored
        active += last is not None and last >= since
        if not resume_counts.get(u.id):
            no_resume.append(u.name)
        cand_rows.append(
            CandidateRow(
                user_id=u.id,
                name=u.name,
                email=u.email,
                program_id=u.program_id,
                program=u.program,
                signed_up_at=u.created_at,
                resumes=int(resume_counts.get(u.id, 0)),
                applications=len(mine_apps),
                scored=scored,
                best_score=whole_score(best[0]) if best else None,
                best_verdict=best[1] if best else None,
                best_job=best[2] if best else None,
                visits=visits,
                active_seconds=seconds,
                videos=videos,
                articles=articles,
                last_active_at=last,
            )
        )
    if no_resume:
        actions.append(
            ActionItem(
                kind="no_resume",
                tone="info",
                title=f"{len(no_resume)} without a resume",
                detail="They can't check a match yet.",
                count=len(no_resume),
                job_id=None,
                job_title=None,
                mine=False,
                owner=None,
                people=no_resume[:NAMES_SHOWN],
            )
        )
    actions.sort(key=lambda a: (_TONE_ORDER[a.tone], not a.mine, -a.count))
    programs = list(
        (
            await session.execute(
                select(Program)
                .where(tenancy.same_org(Program.organization_id, viewer.organization_id))
                .order_by(func.lower(Program.name))
            )
        ).scalars()
    )
    tallies: dict[UUID | None, _Tally] = defaultdict(_Tally)
    members: dict[UUID | None, int] = defaultdict(int)
    for u in accounts:
        members[u.program_id] += 1
        for jc, run in per_user.get(u.id, []):
            score, verdict = _verdict(run, jc.status)
            tallies[u.program_id].add(u.id, score, verdict, briefs[jc.id])
    program_rows = [tallies[p.id].row(p.id, p.name, members[p.id]) for p in programs]
    if members[None]:
        program_rows.append(tallies[None].row(None, NO_PROGRAM, members[None]))
    totals = TeamTotals(
        candidate_accounts=len(accounts),
        with_resume=sum(1 for u in accounts if resume_counts.get(u.id)),
        applications=sum(len(v) for v in per_user.values()),
        scored=scored_total,
        good_fits=good_total,
        strong_fits=strong_total,
        avg_score=_avg(all_scores),
        prep_opened=opened_total,
        engaged=engaged_total,
        active_7d=active,
    )
    return TeamAnalytics(
        totals=totals,
        actions=actions,
        jobs=job_rows,
        candidates=cand_rows,
        programs=program_rows,
    )


async def candidate_profile(session: AsyncSession, viewer: User, user_id: UUID) -> CandidateProfile:
    """One candidate account across every job they checked, with their prep activity."""
    user = await session.get(User, user_id)
    if user is None or user.role != "candidate" or user.organization_id != viewer.organization_id:
        raise NotFoundError("Candidate not found")
    resumes = (
        await session.execute(
            select(CandidateResume, Document)
            .join(Document, Document.id == CandidateResume.document_id)
            .where(CandidateResume.user_id == user.id)
            .order_by(CandidateResume.created_at.desc())
        )
    ).all()
    owner = aliased(User)
    rows = (
        await session.execute(
            select(JobCandidate, Job, ScoringRun, Document, owner.name)
            .join(Candidate, Candidate.id == JobCandidate.candidate_id)
            .join(Job, Job.id == JobCandidate.job_id)
            .join(Document, Document.id == Candidate.resume_document_id)
            .join(owner, owner.id == Job.owner_id)
            .outerjoin(ScoringRun, ScoringRun.id == JobCandidate.run_id)
            .where(Candidate.user_id == user.id, JobCandidate.source == "applied")
            .where(Job.owner_id.in_(tenancy.staff_ids(viewer.organization_id)))
            .order_by(JobCandidate.updated_at.desc())
        )
    ).all()
    briefs = await engagement_service.briefs(session, [r[0].id for r in rows])
    states = await _prep_states(session, [r[1] for r in rows])
    apps: list[CandidateApplication] = []
    for jc, job, run, document, owner_name in rows:
        score, verdict = _verdict(run, jc.status)
        apps.append(
            CandidateApplication(
                job_candidate_id=jc.id,
                job_id=job.id,
                job_title=job.title,
                company=job.company or None,
                owner=owner_name,
                mine=job.owner_id == viewer.id,
                status=jc.status,
                score=whole_score(score) if score is not None else None,
                verdict=verdict,
                summary=run.role_overlap if run is not None and score is not None else None,
                resume_filename=document.original_filename,
                checked_at=jc.updated_at,
                prep_state=states[job.id],
                engagement=briefs[jc.id],
            )
        )
    lasts = [a.engagement.last_active_at for a in apps if a.engagement.last_active_at]
    return CandidateProfile(
        user_id=user.id,
        name=user.name,
        email=user.email,
        program=user.program,
        signed_up_at=user.created_at,
        resumes=[
            ProfileResume(
                filename=d.original_filename,
                uploaded_at=r.created_at,
                is_default=d.id == user.resume_document_id,
            )
            for r, d in resumes
        ],
        applications=apps,
        visits=sum(a.engagement.visits for a in apps),
        active_seconds=sum(a.engagement.active_seconds for a in apps),
        videos=sum(a.engagement.videos_watched for a in apps),
        articles=sum(a.engagement.articles_opened for a in apps),
        last_active_at=max(lasts) if lasts else None,
    )


async def job_analytics(session: AsyncSession, viewer: User, job_id: UUID) -> JobAnalytics:
    """One job's applicants (candidates who checked it from their account) by programme:
    who matched and who prepared; then each applicant. Team-wide like the overview."""
    owner = aliased(User)
    found = (
        await session.execute(
            select(Job, owner.name)
            .join(owner, owner.id == Job.owner_id)
            .where(Job.id == job_id, Job.owner_id.in_(tenancy.staff_ids(viewer.organization_id)))
        )
    ).first()
    if found is None:
        raise NotFoundError("Job not found")
    job, owner_name = found
    everyone = (
        await session.execute(
            select(JobCandidate, Candidate, ScoringRun)
            .join(Candidate, Candidate.id == JobCandidate.candidate_id)
            .outerjoin(ScoringRun, ScoringRun.id == JobCandidate.run_id)
            .where(JobCandidate.job_id == job.id)
        )
    ).all()
    briefs = await engagement_service.briefs(session, [r[0].id for r in everyone])
    state = (await _prep_states(session, [job]))[job.id]
    reports = (await _open_reports(session, [job], viewer.organization_id))[job.id]
    row = _job_row(
        job, owner_name, job.owner_id == viewer.id, list(everyone), briefs, state, reports
    )

    accounts = {
        u.id: u
        for u in (
            await session.execute(
                select(User).where(
                    User.id.in_([c.user_id for jc, c, _ in everyone if c.user_id is not None])
                )
            )
        )
        .unique()
        .scalars()
    }
    tallies: dict[UUID | None, _Tally] = defaultdict(_Tally)
    names: dict[UUID | None, str] = {None: NO_PROGRAM}
    applicants: list[JobApplicant] = []
    for jc, cand, run in everyone:
        user = accounts.get(cand.user_id) if cand.user_id else None
        if jc.source != "applied" or user is None:
            continue  # team uploads: on the job page, not in student analytics
        score, verdict = _verdict(run, jc.status)
        b = briefs[jc.id]
        tallies[user.program_id].add(user.id, score, verdict, b)
        if user.program_id is not None and user.program:
            names[user.program_id] = user.program
        applicants.append(
            JobApplicant(
                job_candidate_id=jc.id,
                user_id=user.id,
                name=user.name,
                email=user.email,
                program_id=user.program_id,
                program=user.program,
                status=jc.status,
                score=whole_score(score) if score is not None else None,
                verdict=verdict,
                engagement=b,
            )
        )
    applicants.sort(key=lambda a: (-(Decimal(a.score) if a.score else Decimal(-1)), a.name.lower()))
    return JobAnalytics(
        job=row,
        programs=_by_engagement([t.row(pid, names[pid]) for pid, t in tallies.items()]),
        applicants=applicants,
    )
