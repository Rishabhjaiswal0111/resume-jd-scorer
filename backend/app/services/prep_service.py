"""Interview-prep packs: news and videos that help a candidate prepare for a job.

A pack is gathered in the background (a `prep_fetches` row is the queue item, claimed by
the worker like job parses) and is never on a request's critical path:

    queue_fetch()  -> prep_fetches(status=queued)
    worker         -> PrepGatherer.gather(fetch_id): rubric -> queries -> providers ->
                      prep_resources, timings, notes -> status ready | failed
    job_pack()     -> the latest ready fetch, grouped for the page

Rules (docs/adr/0008):
- No DB transaction is held during an HTTP call (ADR-0007); each read commits first.
- One source failing (rate limit, quota, no key) is a note, not a failure. The fetch fails
  only when every search failed.
- A search already answered (same provider + query) is reused, with no expiry, instead of
  asking the source again: YouTube allows ~100 searches a day and Google News answers 429
  after ~20 quick ones. So the same JD costs credits once, however many candidates open
  it; only a changed JD (new searches) or the recruiter's Refresh asks again. A Refresh
  whose search fails (quota, 429) keeps the stored result rather than losing it.
- Every gathering stores its timings (news_ms, yt_search_ms, yt_videos_ms, total_ms).
- Every outside request is an `api_calls` row with who and why (ADR-0011): a gathering
  records its trigger (jd_ready, refresh, company_changed) and the user it ran for.
- Stored YouTube data is kept at most VIDEO_KEEP_DAYS unless refreshed (YouTube's policy,
  ADR-0011): app/services/prep_recheck.py renews it with videos.list (no search); older
  rows are never shown, reused or kept.
"""

import asyncio
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.call_context import calls_for, current
from app.core.config import Settings
from app.core.errors import NotFoundError, PrepRefreshTooSoonError, ValidationFailedError
from app.core.http_trace import traced_client
from app.core.logging import get_logger
from app.core.timing import Timings, elapsed_ms
from app.db.models import (
    PREP_CONTROL_SECTIONS,
    ApiCall,
    CompanyProfile,
    Job,
    PrepBlockedItem,
    PrepFetch,
    PrepHiddenItem,
    PrepReport,
    PrepResource,
    Rubric,
    User,
)
from app.prep.company import CompanyFacts, Wikimedia, company_key
from app.prep.content import RULES_VERSION, quality, unsafe_reason, video_reason
from app.prep.providers import Found, GoogleNews, ProviderError, YouTube
from app.prep.queries import PrepQuery, build_queries, news_worthy
from app.schemas.prep import (
    BlockedItem,
    CompanyFigure,
    CompanyProfileView,
    ItemReport,
    JobCompanyUpdate,
    PrepItem,
    PrepPack,
    PrepReview,
    PrepTopic,
)

log = get_logger(__name__)

PER_QUERY = 3  # items kept per search
# Asked from YouTube per search: the same quota cost whatever the number (<= 50), and
# enough left after the content rules drop Shorts, off-topic or unsafe videos.
VIDEO_CANDIDATES = 25
MAX_DROPPED_LOGGED = 25  # per search, in prep_fetches.searches[].dropped
MAX_NEWS = 12
YOUTUBE_CONCURRENCY = 3
ACTIVE = ("queued", "fetching")
# YouTube API data may be stored at most 30 days unless refreshed (Developer Policies
# III.E.4, read 2026-11-26). Older video rows are not shown, not reused, and deleted.
VIDEO_KEEP_DAYS = 30
# A YouTube error after which further searches in the same fetch are pointless.
_YOUTUBE_STOP = {"not_configured", "quota_exceeded", "bad_key"}

NOTE_TEXT = {
    "youtube:not_configured": "Videos are off: add a YouTube Data API key (YOUTUBE_API_KEY).",
    "youtube:quota_exceeded": "YouTube's daily search quota is used up; refresh tomorrow "
    "for videos.",
    "youtube:bad_key": "The YouTube API key was rejected; check YOUTUBE_API_KEY.",
    "google_news:rate_limited": "Google News asked us to slow down, so some news may be "
    "missing. Refresh later.",
    "no_company": "Add the company name to include news about the company.",
    "no_topics": "No key skills were found in the job description to search for.",
    "company_not_found": "No company profile found for this name.",
    "wikimedia:rate_limited": "Wikipedia / Wikidata asked us to slow down; the company "
    "profile will be added on the next refresh.",
    "youtube:budget": "Today's YouTube search allowance is used up; refresh tomorrow for videos.",
    "youtube:details_quota_exceeded": "YouTube found videos but refused to let us check them "
    "(its 'Queries per day' quota), so none are shown. Refresh once the quota allows.",
    "youtube:kept_previous": "YouTube couldn't be searched just now (e.g. the daily quota "
    "is used up), so the videos found before are shown.",
    "google_news:kept_previous": "Google News couldn't be searched just now, so the news "
    "found before is shown.",
}


# ---------------------------------------------------------------------- queueing


async def latest_fetch(session: AsyncSession, job_id: UUID) -> PrepFetch | None:
    stmt = (
        select(PrepFetch)
        .where(PrepFetch.job_id == job_id, PrepFetch.job_candidate_id.is_(None))
        .order_by(PrepFetch.created_at.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def queue_fetch(
    session: AsyncSession,
    settings: Settings,
    job_id: UUID,
    *,
    inputs_changed: bool = False,
    fresh: bool = False,
    trigger: str,
    requested_by: UUID | None = None,
) -> bool:
    """Queue a gathering for the job unless one is already waiting (or running). The caller
    commits. False when prep packs are switched off or one is already queued.

    `fresh` (the recruiter's Refresh): ask every source again instead of reusing stored
    searches. Everything else reuses them, so it spends no new credits on known searches.

    `inputs_changed` (a new company): a gathering that is already running read the old
    company, so a new one is queued behind it; the newest one is what the page shows.

    `trigger` / `requested_by`: why and for whom, recorded on every call it makes."""
    if not settings.prep_enabled:
        return False
    latest = await latest_fetch(session, job_id)
    if latest is not None and (
        latest.status == "queued" or (latest.status == "fetching" and not inputs_changed)
    ):
        if fresh and latest.status == "queued":
            latest.fresh = True
            latest.trigger, latest.requested_by = trigger, requested_by
        return False
    session.add(
        PrepFetch(
            job_id=job_id,
            status="queued",
            notes=[],
            fresh=fresh,
            trigger=trigger,
            requested_by=requested_by,
        )
    )
    await session.flush()
    return True


async def on_job_ready(
    session: AsyncSession, settings: Settings, job_id: UUID, rubric: Rubric
) -> None:
    """A job's rubric is ready: prefill company / industry (never over a recruiter's edit)
    and queue its first pack. The caller commits."""
    await session.execute(
        update(Job)
        .where(Job.id == job_id)
        .values(
            company=func.coalesce(Job.company, rubric.company),
            industry=func.coalesce(Job.industry, rubric.industry),
        )
    )
    owner = (await session.execute(select(Job.owner_id).where(Job.id == job_id))).scalar()
    await queue_fetch(session, settings, job_id, trigger="jd_ready", requested_by=owner)


async def refresh(session: AsyncSession, settings: Settings, job: Job) -> None:
    if not settings.prep_enabled:
        raise ValidationFailedError("Interview prep is switched off (PREP_ENABLED=false)")
    latest = await latest_fetch(session, job.id)
    if latest is not None:
        if latest.status in ACTIVE:
            return
        ready_at = refresh_after(latest, settings)
        if ready_at is not None and ready_at > datetime.now(UTC):
            raise PrepRefreshTooSoonError(
                "This job's prep material was gathered recently. Try again later.",
                details={"next_refresh_at": ready_at.isoformat()},
            )
    _require_ready(job)
    await queue_fetch(
        session,
        settings,
        job.id,
        fresh=True,
        trigger="refresh",
        requested_by=current().user_id or job.owner_id,
    )
    await session.commit()


def refresh_after(latest: PrepFetch, settings: Settings) -> datetime | None:
    """When Refresh is allowed again. The wait protects the YouTube quota and avoids
    hammering the sources, so it follows a gathering that worked or spent quota; after a
    failure that spent nothing (e.g. Google News said 429) the recruiter may retry at once."""
    if latest.status in ACTIVE:
        return None
    if latest.status != "ready" and not latest.yt_units:
        return None
    return latest.created_at + timedelta(hours=settings.prep_refresh_min_hours)


async def update_company(
    session: AsyncSession, settings: Settings, job: Job, body: JobCompanyUpdate
) -> None:
    """Change only the fields sent. A new company means new searches: a fresh pack at once
    (no refresh limit), and a profile hidden for the old company is shown again."""
    sent = body.model_fields_set
    if "company" in sent:
        # "" (not NULL) records "the recruiter cleared it": the JD parse fills only NULL,
        # so a cleared company (e.g. a staffing agency's name) is never put back.
        new_company = " ".join((body.company or "").split())
        changed = new_company != (job.company or "")
        job.company = new_company  # also NULL -> "": an explicit clear before the parse
        if changed:
            job.company_profile_hidden = False  # a new company: show its profile
            if job.status == "ready":
                await queue_fetch(
                    session,
                    settings,
                    job.id,
                    inputs_changed=True,
                    trigger="company_changed",
                    requested_by=current().user_id or job.owner_id,
                )
    if "company_profile_hidden" in sent and body.company_profile_hidden is not None:
        job.company_profile_hidden = body.company_profile_hidden  # explicit wins
    if "prep_review_required" in sent and body.prep_review_required is not None:
        job.prep_review_required = body.prep_review_required
    if "prep_shown" in sent and body.prep_shown is not None:
        job.prep_shown = body.prep_shown
    if "prep_hidden_sections" in sent and body.prep_hidden_sections is not None:
        job.prep_hidden_sections = sorted(set(body.prep_hidden_sections))
    await session.commit()


def _require_ready(job: Job) -> None:
    if job.status != "ready":
        raise ValidationFailedError("The job description hasn't been read yet")


# ---------------------------------------------------------------------- reading


def visible(rows: list[PrepResource]) -> list[PrepResource]:
    """What a pack shows, from every search's stored results (in rank order): a URL found
    by two searches appears once (the first, more specific section wins) and news stops
    at MAX_NEWS items. A video YouTube hasn't confirmed for VIDEO_KEEP_DAYS is left out."""
    seen: set[str] = set()
    news = 0
    out: list[PrepResource] = []
    expired = datetime.now(UTC) - timedelta(days=VIDEO_KEEP_DAYS)
    for row in sorted(rows, key=lambda r: r.rank):
        if row.url in seen:
            continue
        if row.provider == "youtube" and row.checked_at is not None and row.checked_at < expired:
            continue  # not re-checked in time (ADR-0011): never shown
        if row.kind == "news":
            if news >= MAX_NEWS:
                continue
            news += 1
        seen.add(row.url)
        out.append(row)
    return out


def _item(row: PrepResource) -> PrepItem:
    return PrepItem(
        id=row.id,
        kind=row.kind,
        title=row.title,
        url=row.url,
        source_name=row.source_name,
        published_at=row.published_at,
        thumbnail_url=row.thumbnail_url,
        duration_seconds=row.duration_seconds,
        view_count=row.view_count,
    )


def _figure(amount: Any, currency: str | None, as_of: str | None) -> CompanyFigure | None:
    return None if amount is None else CompanyFigure(amount=amount, currency=currency, as_of=as_of)


def profile_view(row: CompanyProfile) -> CompanyProfileView:
    return CompanyProfileView(
        name=row.label or row.name_key,
        description=row.description,
        summary=row.summary,
        wikipedia_url=row.wikipedia_url,
        wikidata_url=f"https://www.wikidata.org/wiki/{row.wikidata_id}",
        website=row.website,
        founded_year=row.founded_year,
        headquarters=row.headquarters,
        ceo=row.ceo,
        industry=row.industry,
        employees=_figure(row.employees, None, row.employees_as_of),
        revenue=_figure(row.revenue, row.revenue_currency, row.revenue_as_of),
        net_income=_figure(row.net_income, row.net_income_currency, row.net_income_as_of),
        stock_exchange=row.stock_exchange,
        ticker=row.ticker,
    )


def profile_row(key: str, facts: CompanyFacts) -> CompanyProfile:
    def money(figure: Any) -> tuple[Any, Any, Any]:
        return (figure.amount, figure.currency, figure.as_of) if figure else (None, None, None)

    revenue, revenue_currency, revenue_as_of = money(facts.revenue)
    net_income, net_income_currency, net_income_as_of = money(facts.net_income)
    return CompanyProfile(
        name_key=key,
        status="found",
        wikidata_id=facts.wikidata_id,
        label=facts.label,
        description=facts.description,
        summary=facts.summary,
        wikipedia_url=facts.wikipedia_url,
        website=facts.website,
        founded_year=facts.founded_year,
        headquarters=facts.headquarters,
        ceo=facts.ceo,
        industry=facts.industry,
        employees=int(facts.employees.amount) if facts.employees else None,
        employees_as_of=facts.employees.as_of if facts.employees else None,
        revenue=revenue,
        revenue_currency=revenue_currency,
        revenue_as_of=revenue_as_of,
        net_income=net_income,
        net_income_currency=net_income_currency,
        net_income_as_of=net_income_as_of,
        stock_exchange=facts.exchange,
        ticker=facts.ticker,
    )


def note_text(code: str) -> str:
    if code in NOTE_TEXT:
        return NOTE_TEXT[code]
    source, _, reason = code.partition(":")
    name = {
        "youtube": "YouTube",
        "google_news": "Google News",
        "wikimedia": "Wikipedia / Wikidata",
    }.get(source, source)
    return f"{name} couldn't be reached ({reason or 'error'}); some results may be missing."


@dataclass
class PackContent:
    """The material of one gathering, minus what the recruiter hid."""

    fetch: PrepFetch | None
    company_profile: CompanyProfileView | None
    company_updates: list[PrepTopic]
    role_videos: list[PrepItem]
    topics: list[PrepTopic]
    hidden: list[PrepItem]
    blocked: list[PrepItem] = field(default_factory=list)


async def _latest_ready(session: AsyncSession, job_id: UUID) -> PrepFetch | None:
    return (
        await session.execute(
            select(PrepFetch)
            .where(
                PrepFetch.job_id == job_id,
                PrepFetch.job_candidate_id.is_(None),
                PrepFetch.status == "ready",
            )
            .order_by(PrepFetch.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def hidden_urls(session: AsyncSession, job_id: UUID) -> set[str]:
    stmt = select(PrepHiddenItem.url).where(PrepHiddenItem.job_id == job_id)
    return set((await session.execute(stmt)).scalars())


async def blocked_urls(session: AsyncSession, organization_id: UUID | None) -> set[str]:
    """Blocked for every job of this institute, plus links the platform blocked for
    everyone (PrepBlockedItem with no institute). Small: a team blocks a handful."""
    stmt = select(PrepBlockedItem.url).where(
        or_(
            PrepBlockedItem.organization_id.is_(None),
            PrepBlockedItem.organization_id == organization_id,
        )
    )
    return set((await session.execute(stmt)).scalars())


async def job_org(session: AsyncSession, job: Job) -> UUID | None:
    """The institute of the job's owner (None: the platform's or a student's own)."""
    return (
        await session.execute(select(User.organization_id).where(User.id == job.owner_id))
    ).scalar_one_or_none()


async def _content(
    session: AsyncSession,
    job: Job,
    fetch: PrepFetch | None,
    hidden: set[str],
    blocked: set[str] | None = None,
) -> PackContent:
    rows: list[PrepResource] = []
    if fetch is not None:
        rows = list(
            (
                await session.execute(
                    select(PrepResource)
                    .where(PrepResource.fetch_id == fetch.id)
                    .order_by(PrepResource.rank)
                )
            ).scalars()
        )
    # Packs gathered before the rule: their business-phrase skill news isn't shown.
    rows = [
        r
        for r in rows
        if not (r.section == "skill" and r.kind == "news" and not news_worthy(r.topic))
    ]
    blocked = blocked or set()
    # Blocked items are dropped before `visible`, so the next result of the same search
    # takes their place (news is capped at MAX_NEWS) and a later gathering can't bring
    # them back.
    allowed = [r for r in rows if r.url not in blocked]
    shown = visible([r for r in allowed if r.url not in hidden])
    removed = visible([r for r in allowed if r.url in hidden])
    banned = visible([r for r in rows if r.url in blocked])
    company_updates: dict[str, PrepTopic] = {}
    by_topic: dict[str, PrepTopic] = {}
    for row in shown:
        if row.section == "company":
            theme = company_updates.setdefault(
                row.topic, PrepTopic(topic=row.topic, videos=[], news=[])
            )
            theme.news.append(_item(row))
        elif row.section == "skill":
            topic = by_topic.setdefault(row.topic, PrepTopic(topic=row.topic, videos=[], news=[]))
            (topic.videos if row.kind == "video" else topic.news).append(_item(row))
    profile: CompanyProfile | None = None
    if fetch is not None and fetch.company_profile_id and not job.company_profile_hidden:
        profile = await session.get(CompanyProfile, fetch.company_profile_id)
    return PackContent(
        fetch=fetch,
        company_profile=profile_view(profile) if profile is not None else None,
        company_updates=list(company_updates.values()),
        role_videos=[_item(r) for r in shown if r.section == "role"],
        topics=list(by_topic.values()),
        hidden=[_item(r) for r in removed],
        blocked=[_item(r) for r in banned],
    )


def _only_sections(content: PackContent, hidden_sections: list[str]) -> PackContent:
    """Drop the sections the recruiter switched off for candidates."""
    off = set(hidden_sections)
    return replace(
        content,
        company_profile=None if "company" in off else content.company_profile,
        company_updates=[] if "updates" in off else content.company_updates,
        role_videos=[] if "role" in off else content.role_videos,
        topics=[] if "skill" in off else content.topics,
    )


async def candidate_content(
    session: AsyncSession, job: Job, also_hide: set[str] | None = None
) -> PackContent:
    """What candidates may see: the approved gathering when review is on (nothing until
    one is approved), else the newest; never what the recruiter hid or blocked, a section
    they switched off, nor `also_hide` (what this candidate reported). Nothing at all when
    the recruiter turned prep off for the job."""
    fetch: PrepFetch | None
    if not job.prep_shown:
        return PackContent(
            fetch=None,
            company_profile=None,
            company_updates=[],
            role_videos=[],
            topics=[],
            hidden=[],
        )
    if job.prep_review_required:
        fetch = (
            await session.get(PrepFetch, job.prep_approved_fetch_id)
            if job.prep_approved_fetch_id
            else None
        )
        if fetch is not None and fetch.status != "ready":
            fetch = None
    else:
        fetch = await _latest_ready(session, job.id)
    hidden = await hidden_urls(session, job.id) | (also_hide or set())
    blocked = await blocked_urls(session, await job_org(session, job))
    content = await _content(session, job, fetch, hidden, blocked)
    return _only_sections(content, job.prep_hidden_sections or [])


def _review(job: Job, shown: PrepFetch | None) -> PrepReview:
    if not job.prep_review_required:
        sees = "latest"
    elif job.prep_approved_fetch_id is None:
        sees = "nothing"
    elif shown is not None and job.prep_approved_fetch_id == shown.id:
        sees = "approved"
    else:
        sees = "approved_older"
    return PrepReview(
        required=job.prep_review_required,
        approved_at=job.prep_approved_at if job.prep_approved_fetch_id else None,
        candidates_see=sees,
    )


async def _reports(session: AsyncSession, job_id: UUID, hidden: set[str]) -> list[ItemReport]:
    rows = (
        await session.execute(
            select(
                PrepReport.url,
                func.max(PrepReport.title).label("title"),
                func.max(PrepReport.kind).label("kind"),
                func.count(PrepReport.job_candidate_id.distinct()).label("count"),
                func.array_agg(PrepReport.reason.distinct()).label("reasons"),
                func.max(PrepReport.updated_at).label("last_at"),
            )
            .where(PrepReport.job_id == job_id)
            .group_by(PrepReport.url)
        )
    ).all()
    reports = [
        ItemReport(
            title=r.title,
            url=r.url,
            kind=r.kind,
            count=r.count,
            reasons=sorted(r.reasons),
            last_at=r.last_at,
            hidden=r.url in hidden,
        )
        for r in rows
    ]
    return sorted(reports, key=lambda r: (r.hidden, -r.count, -r.last_at.timestamp()))


async def job_pack(session: AsyncSession, settings: Settings, job: Job) -> PrepPack:
    """The recruiter's view: the newest material, what candidates see of it, hidden items
    and candidates' reports."""
    latest = await latest_fetch(session, job.id)
    shown = latest
    if latest is not None and latest.status != "ready":
        shown = await _latest_ready(session, job.id)
    hidden = await hidden_urls(session, job.id)
    blocked = await blocked_urls(session, await job_org(session, job))
    content = await _content(session, job, shown, hidden, blocked)
    next_refresh = refresh_after(latest, settings) if latest is not None else None
    notes_source = shown if shown is not None else latest
    return PrepPack(
        status=latest.status if latest is not None else "none",
        updating=latest is not None and latest.status in ACTIVE and shown is not None,
        fetched_at=shown.finished_at if shown is not None else None,
        next_refresh_at=next_refresh if next_refresh and next_refresh > datetime.now(UTC) else None,
        company=job.company or None,
        company_profile=content.company_profile,
        company_profile_hidden=job.company_profile_hidden,
        company_updates=content.company_updates,
        role_videos=content.role_videos,
        topics=content.topics,
        notes=[note_text(n) for n in (notes_source.notes if notes_source else [])],
        error_message=latest.error_message if latest is not None else None,
        review=_review(job, shown),
        hidden=content.hidden,
        blocked=content.blocked,
        reports=await _reports(session, job.id, hidden | blocked),
        shown=job.prep_shown,
        hidden_sections=[s for s in PREP_CONTROL_SECTIONS if s in (job.prep_hidden_sections or [])],
    )


async def approve(session: AsyncSession, job: Job) -> None:
    """Candidates now see the pack the recruiter is looking at (the newest ready one)."""
    shown = await _latest_ready(session, job.id)
    if shown is None:
        raise ValidationFailedError("There is no prep material to approve yet")
    job.prep_approved_fetch_id = shown.id
    job.prep_approved_at = datetime.now(UTC)
    await session.commit()


async def _resource(session: AsyncSession, job_id: UUID, url: str) -> PrepResource:
    row = (
        await session.execute(
            select(PrepResource)
            .join(PrepFetch, PrepFetch.id == PrepResource.fetch_id)
            .where(PrepFetch.job_id == job_id, PrepResource.url == url)
            .order_by(PrepResource.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("That item isn't in this job's prep material")
    return row


async def hide(session: AsyncSession, owner: User, job: Job, url: str) -> None:
    """Remove a video / article from the pack for every candidate (also after refresh)."""
    item = await _resource(session, job.id, url)
    await session.execute(
        pg_insert(PrepHiddenItem)
        .values(job_id=job.id, url=item.url, title=item.title, kind=item.kind, hidden_by=owner.id)
        .on_conflict_do_nothing(constraint="uq_prep_hidden_items_job_id_url")
    )
    await session.commit()


async def unhide(session: AsyncSession, job: Job, url: str) -> None:
    await session.execute(
        delete(PrepHiddenItem).where(PrepHiddenItem.job_id == job.id, PrepHiddenItem.url == url)
    )
    await session.commit()


async def block(session: AsyncSession, user: User, job: Job, url: str) -> None:
    """Never show this video / article again, in any job's pack (blacklist)."""
    item = await _resource(session, job.id, url)
    await session.execute(
        pg_insert(PrepBlockedItem)
        .values(
            url=item.url,
            title=item.title,
            kind=item.kind,
            blocked_by=user.id,
            job_id=job.id,
            organization_id=user.organization_id,
        )
        .on_conflict_do_nothing(constraint="uq_prep_blocked_items_organization_id_url")
    )
    await session.commit()
    log.info("prep_item_blocked", job_id=str(job.id), kind=item.kind)


async def unblock(session: AsyncSession, user: User, url: str) -> None:
    result = await session.execute(
        delete(PrepBlockedItem).where(
            PrepBlockedItem.url == url,
            PrepBlockedItem.organization_id.is_not_distinct_from(user.organization_id),
        )
    )
    await session.commit()
    if not getattr(result, "rowcount", 0):
        raise NotFoundError("That link isn't blocked")


async def list_blocked(session: AsyncSession, user: User) -> list[BlockedItem]:
    """This institute's blocked links (the platform's own for a platform admin)."""
    rows = (
        await session.execute(
            select(PrepBlockedItem, User.name, Job.title)
            .outerjoin(User, User.id == PrepBlockedItem.blocked_by)
            .outerjoin(Job, Job.id == PrepBlockedItem.job_id)
            .where(PrepBlockedItem.organization_id.is_not_distinct_from(user.organization_id))
            .order_by(PrepBlockedItem.created_at.desc())
        )
    ).all()
    return [
        BlockedItem(
            url=b.url,
            title=b.title,
            kind=b.kind,
            blocked_at=b.created_at,
            blocked_by=name,
            job_title=title,
        )
        for b, name, title in rows
    ]


# ---------------------------------------------------------------------- gathering


@dataclass
class _Outcome:
    query: PrepQuery
    found: list[Found] = field(default_factory=list)
    cached: bool = False
    error: str | None = None
    searched_at: str | None = None  # a reused result keeps the time it was really searched
    kept: bool = False  # a Refresh's search failed: the stored result is shown instead
    # Found but not shown, with the content rule that dropped it (audit trail).
    dropped: list[dict[str, str]] = field(default_factory=list)


def _drop(outcome: "_Outcome", title: str, url: str, reason: str) -> None:
    if len(outcome.dropped) < MAX_DROPPED_LOGGED:
        outcome.dropped.append({"title": title[:200], "url": url, "reason": reason})


class PrepGatherer:
    """Runs one `prep_fetches` row end to end. Owns an httpx client (close with aclose)."""

    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        transport: httpx.AsyncBaseTransport | None = None,
        wikimedia_gap_seconds: float | None = None,
    ) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        # Every request is recorded with who and why (api_calls); tests pass a fake transport.
        self._http = traced_client(
            transport=transport,
            sessionmaker=sessionmaker,
            timeout=settings.prep_http_timeout_seconds,
            follow_redirects=False,
        )
        key = settings.youtube_api_key.get_secret_value() if settings.youtube_api_key else None
        self._news = GoogleNews(self._http)
        self._youtube_key = key
        self._wikimedia = Wikimedia(
            self._http, settings.wikimedia_contact, gap_seconds=wikimedia_gap_seconds
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    @property
    def http(self) -> httpx.AsyncClient:
        return self._http

    @property
    def youtube_key(self) -> str | None:
        return self._youtube_key

    async def _context(self, fetch_id: UUID) -> tuple[PrepFetch, Job, Rubric] | None:
        async with self._sessionmaker() as session:
            fetch = await session.get(PrepFetch, fetch_id)
            job = await session.get(Job, fetch.job_id) if fetch else None
            rubric = await session.get(Rubric, job.rubric_id) if job and job.rubric_id else None
            await session.commit()
        if fetch is None or job is None:
            return None
        if rubric is None:
            await self._finish(
                fetch_id, Timings(), status="failed", error=("PREP_NO_RUBRIC", "Job not read")
            )
            return None
        return fetch, job, rubric

    async def _cached(
        self, query: PrepQuery, fetch_id: UUID, *, any_age: bool = False
    ) -> _Outcome | None:
        """The latest successful run of exactly this search. Empty results count too (no
        point asking again). Kept for good unless a cache age is configured; the age is from
        when the source was really asked, so reusing a result never makes it look fresher.
        `any_age`: the fallback when a Refresh's search failed."""
        hours = (
            self._settings.prep_video_cache_hours
            if query.provider == "youtube"
            else self._settings.prep_news_cache_hours
        )
        since = (
            datetime.now(UTC) - timedelta(hours=hours)
            if hours is not None and not any_age
            else datetime(1970, 1, 1, tzinfo=UTC)
        )
        async with self._sessionmaker() as session:
            hit = (
                await session.execute(
                    text(
                        """SELECT f.id, s->>'searched_at' FROM prep_fetches f,
                               jsonb_array_elements(f.searches) AS s
                           WHERE f.status = 'ready' AND f.id <> :fetch_id
                             AND s->>'provider' = :provider AND s->>'query' = :query
                             AND s->'error' = 'null'::jsonb
                             AND s->>'rules' = :rules
                             AND (s->>'searched_at')::timestamptz > :since
                             -- complete: no row deleted since (expired, failed a re-check)
                             AND (s->>'count')::int = (
                               SELECT count(*) FROM prep_resources r
                               WHERE r.fetch_id = f.id AND r.query = :query)
                             AND NOT EXISTS (
                               SELECT 1 FROM prep_resources r
                               WHERE r.fetch_id = f.id AND r.provider = 'youtube'
                                 AND r.query = :query AND r.checked_at < :expired)
                           ORDER BY (s->>'searched_at')::timestamptz DESC LIMIT 1"""
                    ),
                    {
                        "fetch_id": fetch_id,
                        "provider": query.provider,
                        "query": query.query,
                        "since": since,
                        "rules": str(RULES_VERSION),
                        "expired": datetime.now(UTC) - timedelta(days=VIDEO_KEEP_DAYS),
                    },
                )
            ).one_or_none()
            rows: list[PrepResource] = []
            if hit is not None:
                rows = list(
                    (
                        await session.execute(
                            select(PrepResource)
                            .where(
                                PrepResource.fetch_id == hit[0],
                                PrepResource.provider == query.provider,
                                PrepResource.query == query.query,
                            )
                            .order_by(PrepResource.rank)
                        )
                    ).scalars()
                )
            await session.commit()
        if hit is None:
            return None
        found = [
            Found(
                title=r.title,
                url=r.url,
                source_name=r.source_name,
                published_at=r.published_at,
                thumbnail_url=r.thumbnail_url,
                duration_seconds=r.duration_seconds,
                view_count=r.view_count,
                checked_at=r.checked_at,  # reuse never makes the data look fresher
            )
            for r in rows
        ]
        return _Outcome(query, found, cached=True, searched_at=hit[1])

    async def _keep_previous(self, outcomes: list[_Outcome], fetch_id: UUID) -> None:
        """A Refresh whose searches failed shows what those searches found before."""
        for i, outcome in enumerate(outcomes):
            if outcome.error and not outcome.found:
                stored = await self._cached(outcome.query, fetch_id, any_age=True)
                if stored is not None:
                    stored.kept = True
                    outcomes[i] = stored

    async def _news_outcomes(
        self, queries: list[PrepQuery], fetch_id: UUID, *, fresh: bool = False
    ) -> list[_Outcome]:
        """One at a time: Google News rate-limits bursts. Stop at the first 429."""
        outcomes: list[_Outcome] = []
        limited = False
        for query in queries:
            cached = None if fresh else await self._cached(query, fetch_id)
            if cached is not None:
                outcomes.append(cached)
                continue
            if limited:
                outcomes.append(_Outcome(query, error="rate_limited"))
                continue
            try:
                found = await self._news.search(query, PER_QUERY * 2)
                outcome = _Outcome(query)
                for item in found:
                    reason = unsafe_reason(item.title)
                    if reason:
                        _drop(outcome, item.title, item.url, reason)
                    else:
                        outcome.found.append(item)
                outcome.found = outcome.found[:PER_QUERY]
                outcomes.append(outcome)
            except ProviderError as error:
                limited = error.code == "rate_limited"
                outcomes.append(_Outcome(query, error=error.code))
        if fresh:
            await self._keep_previous(outcomes, fetch_id)
        return outcomes

    async def _video_outcomes(
        self,
        queries: list[PrepQuery],
        fetch_id: UUID,
        youtube: YouTube,
        timings: Timings,
        *,
        fresh: bool = False,
    ) -> list[_Outcome]:
        outcomes = await self._search_videos(queries, fetch_id, youtube, timings, fresh=fresh)
        if fresh:
            await self._keep_previous(outcomes, fetch_id)
        return outcomes

    async def _search_videos(
        self,
        queries: list[PrepQuery],
        fetch_id: UUID,
        youtube: YouTube,
        timings: Timings,
        *,
        fresh: bool,
    ) -> list[_Outcome]:
        outcomes: list[_Outcome] = []
        to_search: list[_Outcome] = []
        for query in queries:
            cached = None if fresh else await self._cached(query, fetch_id)
            if cached is None:
                cached = _Outcome(query)
                to_search.append(cached)
            outcomes.append(cached)
        if not to_search:
            return outcomes
        if not youtube.configured:
            for outcome in to_search:
                outcome.error = "not_configured"
            return outcomes

        allowed = await self._searches_left_today()
        for outcome in to_search[allowed:]:
            outcome.error = "budget"
        to_search = to_search[:allowed]

        gate = asyncio.Semaphore(YOUTUBE_CONCURRENCY)
        stop = asyncio.Event()

        async def one(outcome: _Outcome) -> None:
            async with gate:
                if stop.is_set():
                    outcome.error = "skipped"
                    return
                try:
                    outcome.found = await youtube.search(outcome.query, VIDEO_CANDIDATES)
                except ProviderError as error:
                    outcome.error = error.code
                    if error.code in _YOUTUBE_STOP:
                        stop.set()

        with timings.step("yt_search_ms"):
            await asyncio.gather(*(one(o) for o in to_search))
        searched = [f for o in to_search for f in o.found]
        if searched:
            try:
                with timings.step("yt_videos_ms"):
                    checked = await youtube.details(searched)
                    # Channel size (one more unit): unknown when YouTube refuses it.
                    checked = await youtube.channels(checked)
                    detailed = {f.url: f for f in checked}
            except ProviderError as error:
                # Without YouTube's facts (age rating, category, ...) a video can't be
                # checked, so none is shown: certain or nothing.
                for outcome in to_search:
                    for f in outcome.found:
                        _drop(outcome, f.title, f.url, "unchecked")
                    outcome.found = []
                    outcome.error = outcome.error or f"details_{error.code}"
                return outcomes
            region = self._settings.prep_region
            for outcome in to_search:
                kept = []
                for f in outcome.found:
                    # Facts are per video; the title stays this search's own result.
                    facts = detailed.get(f.url)
                    video = (
                        replace(
                            f,
                            duration_seconds=facts.duration_seconds,
                            view_count=facts.view_count,
                            facts=facts.facts,
                        )
                        if facts is not None
                        else f
                    )
                    reason = (
                        "unchecked"
                        if video.facts is None
                        else video_reason(
                            video.facts,
                            title=video.title,
                            published_at=video.published_at,
                            section=outcome.query.section,
                            topic=outcome.query.topic,
                            region=region,
                        )
                    )
                    if reason:
                        _drop(outcome, video.title, video.url, reason)
                    else:
                        kept.append(video)
                # Best first (reach, channel, length, age), YouTube's order as tiebreak.
                ranked = sorted(
                    enumerate(kept),
                    key=lambda iv: -quality(iv[1].facts, iv[1].published_at, iv[0]),
                )
                outcome.found = [v for _, v in ranked][:PER_QUERY]
        return outcomes

    async def _searches_left_today(self) -> int:
        """YouTube searches still allowed today (YouTube's day ends at midnight Pacific):
        stopping here costs nothing, while a refused call still costs quota."""
        day_start = (
            datetime.now(ZoneInfo("America/Los_Angeles"))
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .astimezone(UTC)
        )
        async with self._sessionmaker() as session:
            # Every search.list request, whatever made it (api_calls: ADR-0011).
            used = (
                await session.execute(
                    select(func.count()).where(
                        ApiCall.service == "youtube",
                        ApiCall.operation == "search.list",
                        ApiCall.created_at >= day_start,
                    )
                )
            ).scalar_one()
            await session.commit()
        return max(0, self._settings.youtube_daily_searches - int(used))

    async def _company_profile(
        self, company: str | None, timings: Timings, notes: list[str]
    ) -> UUID | None:
        """The profile to show for this company (cached per name), or None."""
        key = company_key(company or "")
        if not key:
            return None
        now = datetime.now(UTC)
        async with self._sessionmaker() as session:
            latest = (
                await session.execute(
                    select(CompanyProfile)
                    .where(CompanyProfile.name_key == key, CompanyProfile.status != "failed")
                    .order_by(CompanyProfile.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
            await session.commit()
        if latest is not None:
            days = (
                self._settings.prep_company_cache_days
                if latest.status == "found"
                else self._settings.prep_company_not_found_days
            )
            if latest.created_at > now - timedelta(days=days):
                timings.note("company_cached", True)
                if latest.status == "not_found":
                    notes.append("company_not_found")
                    return None
                return latest.id
        started, before = time.perf_counter(), self._wikimedia.requests
        row: CompanyProfile
        try:
            with timings.step("company_ms"):
                facts = await self._wikimedia.profile(company or "")
            row = (
                profile_row(key, facts)
                if facts
                else CompanyProfile(name_key=key, status="not_found")
            )
        except ProviderError as error:
            notes.append(f"wikimedia:{error.code}")
            row = CompanyProfile(name_key=key, status="failed", error_code=error.code)
        if row.status == "not_found":
            notes.append("company_not_found")
        row.duration_ms = elapsed_ms(started)
        row.requests = self._wikimedia.requests - before
        async with self._sessionmaker() as session:
            session.add(row)
            await session.commit()
        return row.id if row.status == "found" else None

    async def gather(self, fetch_id: UUID) -> None:
        context = await self._context(fetch_id)
        if context is None:
            return
        fetch, job, rubric = context
        # Every request below is recorded as this gathering's, for whoever asked for it.
        with calls_for(
            fetch.trigger or "unknown",
            user_id=fetch.requested_by,
            job_id=job.id,
            prep_fetch_id=fetch_id,
            origin="worker",
        ):
            await self._gather(fetch, job, rubric)

    async def _gather(self, fetch: PrepFetch, job: Job, rubric: Rubric) -> None:
        timings = Timings()
        fetch_id = fetch.id
        fresh = fetch.fresh
        timings.note("fresh", fresh)
        queries = build_queries(
            title=rubric.title,
            criteria=rubric.criteria,
            company=job.company,
        )
        notes: list[str] = []
        if not job.company:
            notes.append("no_company")
        if not any(q.section == "skill" for q in queries):
            notes.append("no_topics")
        if not job.prep_videos:
            notes.append("videos_off_for_plan")
        youtube = YouTube(self._http, self._youtube_key)

        async def news_step() -> list[_Outcome]:
            with timings.step("news_ms"):
                return await self._news_outcomes(
                    [q for q in queries if q.provider == "google_news"], fetch_id, fresh=fresh
                )

        try:
            # Three different services: in parallel (Wikimedia alone can take ~20 s).
            news, videos, profile_id = await asyncio.gather(
                news_step(),
                self._video_outcomes(
                    # A Free student's own job: no video searches (the YouTube quota is
                    # shared by every client; docs/adr/0018).
                    [q for q in queries if q.provider == "youtube" and job.prep_videos],
                    fetch_id,
                    youtube,
                    timings,
                    fresh=fresh,
                ),
                self._company_profile(job.company, timings, notes),
            )
        except Exception as error:  # a bug, not a source being down: record and re-raise
            await self._finish(
                fetch_id,
                timings,
                status="failed",
                error=("PREP_GATHER_FAILED", type(error).__name__),
                yt_units=youtube.units,
                query_count=len(queries),
            )
            raise
        outcomes = [*news, *videos]
        for outcome in outcomes:
            if outcome.kept:
                code = f"{outcome.query.provider}:kept_previous"
                if code not in notes:
                    notes.append(code)
            elif outcome.error and outcome.error != "skipped":
                code = f"{outcome.query.provider}:{outcome.error}"
                if code not in notes:
                    notes.append(code)
        timings.note("cached_queries", sum(o.cached for o in outcomes))
        timings.note("yt_searches", youtube.searches)
        timings.note("dropped", sum(len(o.dropped) for o in outcomes))

        resources = self._select(outcomes, fetch_id)
        searches = self._searches(outcomes, resources)
        all_failed = bool(outcomes) and all(o.error and not o.found for o in outcomes)
        await self._finish(
            fetch_id,
            timings,
            status="failed" if all_failed else "ready",
            error=("PREP_SOURCES_UNAVAILABLE", "No source could be searched")
            if all_failed
            else None,
            resources=resources,
            notes=notes,
            yt_units=youtube.units,
            query_count=len(queries),
            company_profile_id=profile_id,
            searches=searches,
        )
        log.info(
            "prep_gathered",
            fetch_id=str(fetch_id),
            job_id=str(job.id),
            results=len(resources),
            notes=notes,
            yt_units=youtube.units,
            total_ms=timings.total_ms(),
        )

    @staticmethod
    def _select(outcomes: list[_Outcome], fetch_id: UUID) -> list[PrepResource]:
        """Every search's own results, in pack order: company news, role videos, skill
        videos, skill news. Kept whole (the cache reuses them per search); what is shown
        once is decided when the pack is read (`visible`)."""
        order = {
            ("company", "google_news"): 0,
            ("role", "youtube"): 1,
            ("skill", "youtube"): 2,
            ("skill", "google_news"): 3,
        }
        ranked = sorted(outcomes, key=lambda o: order.get((o.query.section, o.query.provider), 9))
        rows: list[PrepResource] = []
        for outcome in ranked:
            query = outcome.query
            is_news = query.provider == "google_news"
            for item in list({f.url: f for f in outcome.found}.values())[:PER_QUERY]:
                rows.append(
                    PrepResource(
                        fetch_id=fetch_id,
                        kind="news" if is_news else "video",
                        provider=query.provider,
                        section=query.section,
                        topic=query.topic,
                        query=query.query,
                        title=item.title,
                        url=item.url,
                        source_name=item.source_name,
                        published_at=item.published_at,
                        thumbnail_url=item.thumbnail_url,
                        duration_seconds=item.duration_seconds,
                        view_count=item.view_count,
                        rank=len(rows),  # position in the whole pack: topic order kept
                        **({"checked_at": item.checked_at} if item.checked_at else {}),
                    )
                )
        return rows

    @staticmethod
    def _searches(outcomes: list[_Outcome], rows: list[PrepResource]) -> list[dict[str, Any]]:
        now = datetime.now(UTC).isoformat()
        return [
            {
                "provider": o.query.provider,
                "query": o.query.query,
                "count": sum(1 for r in rows if r.query == o.query.query),
                "error": o.error,
                "cached": o.cached,
                "searched_at": o.searched_at or now,
                "rules": str(RULES_VERSION),
                "dropped": o.dropped,
            }
            for o in outcomes
        ]

    async def _finish(
        self,
        fetch_id: UUID,
        timings: Timings,
        *,
        status: str,
        error: tuple[str, str] | None = None,
        resources: list[PrepResource] | None = None,
        notes: list[str] | None = None,
        yt_units: int | None = None,
        query_count: int | None = None,
        company_profile_id: UUID | None = None,
        searches: list[dict[str, Any]] | None = None,
    ) -> None:
        try:
            await self._store(
                fetch_id,
                timings,
                status,
                error,
                resources,
                notes,
                yt_units,
                query_count,
                company_profile_id,
                searches,
            )
        except Exception:
            # Never leave the row "fetching": it would be re-claimed (and re-searched,
            # spending quota) every stale-claim period.
            log.exception("prep_store_failed", fetch_id=str(fetch_id))
            await self._store(
                fetch_id,
                timings,
                "failed",
                ("PREP_STORE_FAILED", "Couldn't save results"),
                None,
                notes,
                yt_units,
                query_count,
                None,
                None,
            )

    async def _store(
        self,
        fetch_id: UUID,
        timings: Timings,
        status: str,
        error: tuple[str, str] | None,
        resources: list[PrepResource] | None,
        notes: list[str] | None,
        yt_units: int | None,
        query_count: int | None,
        company_profile_id: UUID | None,
        searches: list[dict[str, Any]] | None,
    ) -> None:
        async with self._sessionmaker() as session:
            session.add_all(resources or [])
            values: dict[str, Any] = {
                "status": status,
                "finished_at": func.now(),
                "timings": timings.as_dict(),
                "duration_ms": timings.total_ms(),
                "notes": notes or [],
                "yt_units": yt_units,
                "query_count": query_count,
                "company_profile_id": company_profile_id,
                "result_count": len(visible(resources or [])),  # what the pack shows
                "searches": searches or [],
                "error_code": error[0] if error else None,
                "error_message": error[1] if error else None,
            }
            await session.execute(
                update(PrepFetch)
                .where(PrepFetch.id == fetch_id, PrepFetch.status == "fetching")
                .values(**values)
            )
            await session.commit()
