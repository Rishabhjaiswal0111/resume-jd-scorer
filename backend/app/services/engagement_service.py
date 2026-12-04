"""Candidate prep portal: invite links, the activity a candidate's page reports, and the
recruiter's drill-down over it (job -> application -> visit). See docs/adr/0009.

Trust rules (the page runs on the candidate's device, so every report is untrusted):
- An event's time is re-based on the server clock: at = now - (sent_at - event.at),
  so a wrong device clock can't move activity into the past or future.
- Seconds per report are clamped (MAX_REPORTED_SECONDS); a visit's active time never
  exceeds its wall-clock length + 1 minute.
- A video / article is named by the server's prep_resources row for this job; an id from
  another job is dropped. Titles and URLs are never taken from the page.
- Event ids come from the page and are stored once (ON CONFLICT DO NOTHING), so a
  report retried by the browser doesn't count twice.
- "Opened" needs the page's script to run: email and chat link scanners that only fetch
  the URL never count.
"""

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.core.security import new_session_token, token_hash
from app.db.models import (
    Candidate,
    Job,
    JobCandidate,
    PrepEvent,
    PrepFetch,
    PrepInvite,
    PrepReport,
    PrepResource,
    PrepVisit,
    Program,
    User,
)
from app.schemas.engagement import (
    MAX_REPORTED_SECONDS,
    ArticleActivity,
    CandidateEngagement,
    CandidateEngagementRow,
    EngagementBrief,
    InviteView,
    ItemFlag,
    ItemReach,
    JobEngagement,
    PortalPack,
    PortalReport,
    PortalView,
    SectionTime,
    TimelineEvent,
    VideoActivity,
    VisitView,
)
from app.services import practice_service, prep_service

log = get_logger(__name__)

MAX_AWAY_SECONDS = 3600  # news_return: longer than an hour away isn't reading
MAX_CLOCK_SKEW = timedelta(hours=1)  # an event reported more than an hour after it happened
LABEL_MAX = 120
MAX_VISITS_SHOWN = 50
MAX_TIMELINE_EVENTS = 300
TOP_ITEMS = 5
# Time reports, rolled up into totals rather than listed in a visit's timeline.
_ROLLED_UP = ("active", "section", "video_watch")
_VIDEO_EVENTS = ("video_play", "video_pause", "video_end", "video_watch")
_NEWS_EVENTS = ("news_open", "news_return")
# prep_resources.section -> the portal's section names
_RESOURCE_SECTION = {"company": "updates", "role": "role", "skill": "skill"}
_SPACE = re.compile(r"\s+")


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- invites


async def _application(
    session: AsyncSession, owner: User, job_id: UUID, job_candidate_id: UUID
) -> tuple[Job, JobCandidate]:
    job = await session.get(Job, job_id)
    if job is None or job.owner_id != owner.id:
        raise NotFoundError("Job not found")
    jc = await session.get(JobCandidate, job_candidate_id)
    if jc is None or jc.job_id != job.id:
        raise NotFoundError("Candidate not found in this job")
    return job, jc


def _invite_view(invite: PrepInvite, token: str | None = None) -> InviteView:
    status = (
        "revoked"
        if invite.revoked_at is not None
        else "expired"
        if invite.expires_at <= _now()
        else "active"
    )
    return InviteView(
        token=token,
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        status=status,
        first_opened_at=invite.first_opened_at,
        last_seen_at=invite.last_seen_at,
    )


async def _invite_for(session: AsyncSession, job_candidate_id: UUID) -> PrepInvite | None:
    stmt = select(PrepInvite).where(PrepInvite.job_candidate_id == job_candidate_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_invite(
    session: AsyncSession, settings: Settings, owner: User, job_id: UUID, job_candidate_id: UUID
) -> InviteView:
    """A new link for the application, returned once (only its hash is kept). Any older
    link for it stops working; the activity recorded so far is kept."""
    await _application(session, owner, job_id, job_candidate_id)
    token = new_session_token()
    now = _now()
    invite = await _invite_for(session, job_candidate_id)
    if invite is None:
        invite = PrepInvite(job_candidate_id=job_candidate_id)
        session.add(invite)
    invite.token_hash = token_hash(token)
    invite.created_at = now
    invite.expires_at = now + timedelta(days=settings.prep_invite_days)
    invite.revoked_at = None
    await session.commit()
    await session.refresh(invite)
    return _invite_view(invite, token)


async def revoke_invite(
    session: AsyncSession, owner: User, job_id: UUID, job_candidate_id: UUID
) -> None:
    await _application(session, owner, job_id, job_candidate_id)
    invite = await _invite_for(session, job_candidate_id)
    if invite is not None and invite.revoked_at is None:
        invite.revoked_at = _now()
        await session.commit()


# ---------------------------------------------------------------- portal


async def _live_invite(session: AsyncSession, token: str) -> tuple[PrepInvite, JobCandidate, Job]:
    row = (
        await session.execute(
            select(PrepInvite, JobCandidate, Job)
            .join(JobCandidate, JobCandidate.id == PrepInvite.job_candidate_id)
            .join(Job, Job.id == JobCandidate.job_id)
            .where(
                PrepInvite.token_hash == token_hash(token),
                PrepInvite.revoked_at.is_(None),
                PrepInvite.expires_at > _now(),
            )
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("This link isn't valid any more. Ask the recruiter for a new one.")
    return row[0], row[1], row[2]


def first_name(name: str) -> str | None:
    """ "Priya Sharma" -> "Priya"; nothing for a name that is really a file name."""
    word = name.strip().split(" ")[0] if name.strip() else ""
    return word if word.isalpha() and len(word) > 1 else None


async def portal_view(session: AsyncSession, settings: Settings, token: str) -> PortalView:
    """The job's pack for the candidate: only what the recruiter approved (when review is
    on) and never what they hid. Reading it records nothing: link scanners fetch links
    too. The page reports an `open` event once it runs."""
    _, jc, job = await _live_invite(session, token)
    return await application_portal(session, jc, job)


async def application_portal(session: AsyncSession, jc: JobCandidate, job: Job) -> PortalView:
    """The portal for one application, however the candidate reached it (link or account)."""
    candidate = await session.get(Candidate, jc.candidate_id)
    reported = set(
        (
            await session.execute(
                select(PrepReport.url).where(PrepReport.job_candidate_id == jc.id)
            )
        ).scalars()
    )
    content = await prep_service.candidate_content(session, job, also_hide=reported)
    return PortalView(
        job_title=job.title,
        company=job.company or None,
        first_name=first_name(candidate.name) if candidate else None,
        off=not job.prep_shown,
        pack=PortalPack(
            fetched_at=content.fetch.finished_at if content.fetch else None,
            company=job.company or None,
            company_profile=content.company_profile,
            company_updates=content.company_updates,
            role_videos=content.role_videos,
            topics=content.topics,
        ),
    )


async def flag(session: AsyncSession, token: str, body: ItemFlag) -> None:
    """The candidate reports a video / article. Once per candidate and item; the latest
    reason wins. The recruiter sees it on the job's prep tab."""
    _, jc, job = await _live_invite(session, token)
    await flag_for(session, jc, job, body)


async def flag_for(session: AsyncSession, jc: JobCandidate, job: Job, body: ItemFlag) -> None:
    resource = (
        await session.execute(
            select(PrepResource)
            .join(PrepFetch, PrepFetch.id == PrepResource.fetch_id)
            .where(PrepResource.id == body.item_id, PrepFetch.job_id == job.id)
        )
    ).scalar_one_or_none()
    if resource is None:
        raise NotFoundError("That item isn't in this prep material")
    await session.execute(
        insert(PrepReport)
        .values(
            job_id=job.id,
            job_candidate_id=jc.id,
            url=resource.url,
            title=resource.title,
            kind=resource.kind,
            reason=body.reason,
        )
        .on_conflict_do_update(
            constraint="uq_prep_reports_job_candidate_id_url",
            set_={"reason": body.reason, "updated_at": func.now()},
        )
    )
    await session.commit()
    log.info("prep_item_reported", job_id=str(job.id), reason=body.reason)


def _label(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = _SPACE.sub(" ", text).strip()
    return cleaned[:LABEL_MAX] or None


def _seconds(value: float | None, cap: int) -> int | None:
    return None if value is None else min(cap, round(value))


async def record(
    session: AsyncSession, token: str, report: PortalReport, user_agent: str | None
) -> int:
    """Store what the page reported; returns how many events were new."""
    invite, jc, job = await _live_invite(session, token)
    return await record_for(session, invite, jc, job, report, user_agent)


async def record_for(
    session: AsyncSession,
    invite: PrepInvite | None,
    jc: JobCandidate,
    job: Job,
    report: PortalReport,
    user_agent: str | None,
) -> int:
    """`record` for one application (from a link or the candidate's account)."""
    now = _now()

    await session.execute(
        insert(PrepVisit)
        .values(
            id=report.visit_id,
            job_candidate_id=jc.id,
            started_at=now,
            last_seen_at=now,
            device=report.device,
            user_agent=(user_agent or "")[:300] or None,
        )
        .on_conflict_do_nothing(index_elements=[PrepVisit.id])
    )
    visit = (
        await session.execute(
            select(PrepVisit).where(PrepVisit.id == report.visit_id).with_for_update()
        )
    ).scalar_one()
    if visit.job_candidate_id != jc.id:  # a visit id from another link
        raise NotFoundError("Visit not found")

    item_ids = {e.item_id for e in report.events if e.item_id}
    resources: dict[UUID, PrepResource] = {}
    if item_ids:
        stmt = (
            select(PrepResource)
            .join(PrepFetch, PrepFetch.id == PrepResource.fetch_id)
            .where(PrepResource.id.in_(item_ids), PrepFetch.job_id == job.id)
        )
        resources = {r.id: r for r in (await session.execute(stmt)).scalars()}

    sent_at = report.sent_at
    rows: list[dict[str, Any]] = []
    for e in report.events:
        resource = resources.get(e.item_id) if e.item_id else None
        if e.type in _VIDEO_EVENTS and (resource is None or resource.kind != "video"):
            continue
        if e.type in _NEWS_EVENTS and (resource is None or resource.kind != "news"):
            continue
        ago = min(max(sent_at - e.at, timedelta(0)), MAX_CLOCK_SKEW)
        cap = MAX_AWAY_SECONDS if e.type == "news_return" else MAX_REPORTED_SECONDS
        row: dict[str, Any] = {
            "id": e.id,
            "visit_id": visit.id,
            "job_candidate_id": jc.id,
            "type": e.type,
            "at": now - ago,
            "section": e.section,
            "topic": _label(e.topic),
            "label": _label(e.label),
            "seconds": _seconds(e.seconds, cap)
            if e.type in ("active", "section", "video_watch", "news_return")
            else None,
            "position": None,
            "percent": None,
            "resource_id": None,
            "item_kind": None,
            "item_title": None,
            "item_url": None,
        }
        if resource is not None:
            row |= {
                "resource_id": resource.id,
                "item_kind": resource.kind,
                "item_title": resource.title,
                "item_url": resource.url,
                "section": _RESOURCE_SECTION.get(resource.section, e.section),
                "topic": resource.topic,
            }
            if resource.kind == "video" and e.position is not None:
                position = round(e.position)
                if resource.duration_seconds:
                    position = min(position, resource.duration_seconds)
                    row["percent"] = min(100, round(100 * position / resource.duration_seconds))
                row["position"] = position
        if e.type == "section" and row["section"] is None:
            continue
        rows.append(row)

    added: list[Any] = []
    if rows:
        result = await session.execute(
            insert(PrepEvent)
            .values(rows)
            .on_conflict_do_nothing(index_elements=[PrepEvent.id])
            .returning(PrepEvent.type, PrepEvent.seconds)
        )
        added = list(result.all())

    active = sum(s or 0 for t, s in added if t == "active")
    wall = int((now - visit.started_at).total_seconds()) + 60
    visit.active_seconds = min(visit.active_seconds + active, wall)
    visit.last_seen_at = now
    if report.device and not visit.device:
        visit.device = report.device
    if added and invite is not None:
        invite.first_opened_at = invite.first_opened_at or now
        invite.last_seen_at = now
    await session.commit()
    return len(added)


# ---------------------------------------------------------------- recruiter views


def _empty_brief(invited: bool) -> EngagementBrief:
    return EngagementBrief(
        invited=invited,
        opened_at=None,
        last_active_at=None,
        visits=0,
        active_seconds=0,
        videos_watched=0,
        video_seconds=0,
        articles_opened=0,
    )


async def briefs(
    session: AsyncSession, job_candidate_ids: list[UUID]
) -> dict[UUID, EngagementBrief]:
    """Each application's activity in a line, in three grouped queries."""
    if not job_candidate_ids:
        return {}
    invites = {
        i.job_candidate_id: i
        for i in (
            await session.execute(
                select(PrepInvite).where(PrepInvite.job_candidate_id.in_(job_candidate_ids))
            )
        ).scalars()
    }
    visits = {
        r.job_candidate_id: r
        for r in (
            await session.execute(
                select(
                    PrepVisit.job_candidate_id,
                    func.count().label("visits"),
                    func.coalesce(func.sum(PrepVisit.active_seconds), 0).label("active"),
                    func.min(PrepVisit.started_at).label("first"),
                    func.max(PrepVisit.last_seen_at).label("last"),
                )
                .where(PrepVisit.job_candidate_id.in_(job_candidate_ids))
                .group_by(PrepVisit.job_candidate_id)
            )
        ).all()
    }
    items = {
        r.job_candidate_id: r
        for r in (
            await session.execute(
                select(
                    PrepEvent.job_candidate_id,
                    func.count(PrepEvent.item_url.distinct())
                    .filter(PrepEvent.type == "video_play")
                    .label("videos"),
                    func.coalesce(
                        func.sum(PrepEvent.seconds).filter(PrepEvent.type == "video_watch"), 0
                    ).label("video_seconds"),
                    func.count(PrepEvent.item_url.distinct())
                    .filter(PrepEvent.type == "news_open")
                    .label("articles"),
                )
                .where(PrepEvent.job_candidate_id.in_(job_candidate_ids))
                .group_by(PrepEvent.job_candidate_id)
            )
        ).all()
    }
    practised = await practice_service.practised_counts(session, job_candidate_ids)
    practice_totals = await practice_service.totals_for(session, job_candidate_ids)
    out: dict[UUID, EngagementBrief] = {}
    for jc_id in job_candidate_ids:
        invite = invites.get(jc_id)
        brief = _empty_brief(invited=invite is not None and invite.revoked_at is None)
        v, i = visits.get(jc_id), items.get(jc_id)
        if v is not None:
            brief.visits = v.visits
            brief.active_seconds = int(v.active)
            brief.opened_at = (invite.first_opened_at if invite else None) or v.first
            brief.last_active_at = v.last
        if i is not None:
            brief.videos_watched = i.videos
            brief.video_seconds = int(i.video_seconds)
            brief.articles_opened = i.articles
        brief.practice_total = practice_totals.get(jc_id)
        # A tick on a question from an older set must not read "12 of 10".
        brief.practised = min(practised.get(jc_id, 0), brief.practice_total or 0)
        out[jc_id] = brief
    return out


def _sections(rows: list[Any]) -> list[SectionTime]:
    return sorted(
        (
            SectionTime(section=r.section, topic=r.topic, seconds=int(r.seconds))
            for r in rows
            if r.seconds
        ),
        key=lambda s: -s.seconds,
    )


def _sections_query(job_candidate_ids: list[UUID]) -> Any:
    return (
        select(
            PrepEvent.section,
            PrepEvent.topic,
            func.sum(PrepEvent.seconds).label("seconds"),
        )
        .where(PrepEvent.job_candidate_id.in_(job_candidate_ids), PrepEvent.type == "section")
        .group_by(PrepEvent.section, PrepEvent.topic)
    )


def _timeline_event(e: PrepEvent) -> TimelineEvent:
    return TimelineEvent(
        at=e.at,
        type=e.type,
        title=e.item_title or e.label,
        section=e.section,
        topic=e.topic,
        seconds=e.seconds,
        percent=e.percent,
    )


async def candidate_engagement(
    session: AsyncSession, owner: User, job_id: UUID, job_candidate_id: UUID
) -> CandidateEngagement:
    await _application(session, owner, job_id, job_candidate_id)
    invite = await _invite_for(session, job_candidate_id)
    brief = (await briefs(session, [job_candidate_id]))[job_candidate_id]
    sections = _sections(list((await session.execute(_sections_query([job_candidate_id]))).all()))

    item_events = list(
        (
            await session.execute(
                select(PrepEvent, PrepResource.duration_seconds, PrepResource.source_name)
                .outerjoin(PrepResource, PrepResource.id == PrepEvent.resource_id)
                .where(
                    PrepEvent.job_candidate_id == job_candidate_id,
                    PrepEvent.item_url.is_not(None),
                )
                .order_by(PrepEvent.at)
            )
        ).all()
    )
    videos: dict[str, VideoActivity] = {}
    articles: dict[str, ArticleActivity] = {}
    for e, duration, source in item_events:
        url = e.item_url or ""
        if e.item_kind == "video":
            v = videos.get(url)
            if v is None:
                v = videos[url] = VideoActivity(
                    title=e.item_title,
                    url=url,
                    topic=e.topic,
                    duration_seconds=duration,
                    plays=0,
                    watched_seconds=0,
                    furthest_percent=None,
                    finished=False,
                    last_at=e.at,
                )
            v.duration_seconds = v.duration_seconds or duration
            v.last_at = e.at
            if e.type == "video_play":
                v.plays += 1
            elif e.type == "video_watch":
                v.watched_seconds += e.seconds or 0
            elif e.type == "video_end":
                v.finished = True
            if e.percent is not None:
                v.furthest_percent = max(v.furthest_percent or 0, e.percent)
            if v.finished:
                v.furthest_percent = 100
        else:
            a = articles.get(url)
            if a is None:
                a = articles[url] = ArticleActivity(
                    title=e.item_title,
                    url=url,
                    topic=e.topic,
                    source_name=source,
                    opens=0,
                    away_seconds=0,
                    last_at=e.at,
                )
            a.source_name = a.source_name or source
            a.last_at = e.at
            if e.type == "news_open":
                a.opens += 1
            elif e.type == "news_return":
                a.away_seconds += e.seconds or 0

    visit_rows = list(
        (
            await session.execute(
                select(PrepVisit)
                .where(PrepVisit.job_candidate_id == job_candidate_id)
                .order_by(PrepVisit.started_at.desc())
                .limit(MAX_VISITS_SHOWN)
            )
        ).scalars()
    )
    timeline: dict[UUID, list[PrepEvent]] = defaultdict(list)
    if visit_rows:
        for e in (
            await session.execute(
                select(PrepEvent)
                .where(
                    PrepEvent.visit_id.in_([v.id for v in visit_rows]),
                    PrepEvent.type.not_in(_ROLLED_UP),
                )
                .order_by(PrepEvent.at)
            )
        ).scalars():
            timeline[e.visit_id].append(e)
    visits = [
        VisitView(
            id=v.id,
            started_at=v.started_at,
            last_seen_at=v.last_seen_at,
            active_seconds=v.active_seconds,
            device=v.device,
            events=[_timeline_event(e) for e in timeline[v.id][:MAX_TIMELINE_EVENTS]],
            events_truncated=len(timeline[v.id]) > MAX_TIMELINE_EVENTS,
        )
        for v in visit_rows
    ]
    return CandidateEngagement(
        invite=_invite_view(invite) if invite else None,
        summary=brief,
        sections=sections,
        videos=sorted(videos.values(), key=lambda v: (-v.watched_seconds, -v.plays)),
        articles=sorted(articles.values(), key=lambda a: (-a.opens, -a.away_seconds)),
        visits=visits,
    )


async def _reach(session: AsyncSession, ids: list[UUID], kind: str) -> list[ItemReach]:
    opened, timed = (
        ("video_play", "video_watch")
        if kind == "video"
        else (
            "news_open",
            "news_return",
        )
    )
    rows = (
        await session.execute(
            select(
                PrepEvent.item_url,
                func.max(PrepEvent.item_title).label("title"),
                func.max(PrepEvent.topic).label("topic"),
                func.count(PrepEvent.job_candidate_id.distinct())
                .filter(PrepEvent.type == opened)
                .label("candidates"),
                func.coalesce(func.sum(PrepEvent.seconds).filter(PrepEvent.type == timed), 0).label(
                    "seconds"
                ),
            )
            .where(PrepEvent.job_candidate_id.in_(ids), PrepEvent.item_kind == kind)
            .group_by(PrepEvent.item_url)
        )
    ).all()
    reach = [
        ItemReach(
            title=r.title,
            url=r.item_url,
            kind=kind,
            topic=r.topic,
            candidates=r.candidates,
            seconds=int(r.seconds),
        )
        for r in rows
        if r.candidates
    ]
    return sorted(reach, key=lambda r: (-r.candidates, -r.seconds))[:TOP_ITEMS]


async def job_engagement(session: AsyncSession, owner: User, job_id: UUID) -> JobEngagement:
    job = await session.get(Job, job_id)
    if job is None or job.owner_id != owner.id:
        raise NotFoundError("Job not found")
    apps = (
        await session.execute(
            select(JobCandidate.id, Candidate.name, User.email, Program.name.label("program"))
            .join(Candidate, Candidate.id == JobCandidate.candidate_id)
            .outerjoin(User, User.id == Candidate.user_id)
            .outerjoin(Program, Program.id == User.program_id)
            .where(JobCandidate.job_id == job_id)
        )
    ).all()
    ids = [a.id for a in apps]
    by_id = await briefs(session, ids)
    rows = sorted(
        (
            CandidateEngagementRow(
                job_candidate_id=a.id,
                name=a.name,
                email=a.email,
                program=a.program,
                engagement=by_id[a.id],
            )
            for a in apps
            if by_id[a.id].invited or by_id[a.id].visits
        ),
        key=lambda r: (-r.engagement.active_seconds, r.name.lower()),
    )
    sections = _sections(list((await session.execute(_sections_query(ids))).all())) if ids else []
    return JobEngagement(
        candidates=len(ids),
        invited=sum(1 for b in by_id.values() if b.invited),
        opened=sum(1 for b in by_id.values() if b.opened_at),
        engaged=sum(1 for b in by_id.values() if b.videos_watched or b.articles_opened),
        active_seconds=sum(b.active_seconds for b in by_id.values()),
        sections=sections,
        top_videos=await _reach(session, ids, "video") if ids else [],
        top_articles=await _reach(session, ids, "news") if ids else [],
        rows=rows,
    )
