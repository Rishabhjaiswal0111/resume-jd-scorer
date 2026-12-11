"""Global search calls: every JSearch request goes through here (docs/adr/0017).

Credits cost money (the plan allows `jsearch_monthly_credits` a month), so:

- **Ledger:** each real call is a `jsearch_calls` row, written *before* the call with 1
  credit reserved (under an advisory lock, so two runs can't both take the last credit),
  then updated with what was charged (`x-rapidapi-billing`). Used this month = the sum.
- **Limit:** a call that would pass the monthly limit is never made.
- **Cache:** a page asked for again within `jsearch_cache_hours` (same query, filters and
  page) is read from the stored answer: no call, no credit.
- **Narrower window:** a query that ran in the last 2 days asks only for the last 3 days
  (`date_posted=3days`), so each credit brings new jobs rather than ones already stored.
- **No retries**, one page per call, and paging stops when a page isn't full.
- No DB transaction is open during a call (ADR-0007). The key goes only in a header.
"""

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.timing import elapsed_ms
from app.db.models import JSearchCall
from app.openings import jsearch
from app.openings.config import Company, Region
from app.openings.sources import USER_AGENT, Posting, SourceError

log = get_logger(__name__)

_BUDGET_LOCK = 7_211_017  # pg advisory lock: one credit reservation at a time
# Ran within this long: ask for the last 3 days only (what is older is stored already).
# Matches the default schedule (jsearch.EVERY_HOURS = 72) with 6 h to spare for the
# scheduler's poll, so a feed on its schedule never asks for the same days twice.
RECENT_HOURS = 78
# These answers can't have been charged: the key or the request was refused.
_NOT_CHARGED = {401, 403, 400, 422}


class FeedSkippedError(SourceError):
    """Not read on purpose (no key, no credits left): recorded as skipped, not failed."""


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(UTC)
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


# Credit pools inside the JSearch plan (docs/adr/0018): the platform's scheduled feed and
# students' own searches each have a monthly limit, so students can't use up the feed.
PLATFORM_POOL = "platform"
STUDENT_POOL = "students"  # ledger rows of student searches carry this feed_key


async def credits_used(
    session: AsyncSession, now: datetime | None = None, pool: str = PLATFORM_POOL
) -> int:
    feed = (
        JSearchCall.feed_key == STUDENT_POOL
        if pool == STUDENT_POOL
        else JSearchCall.feed_key != STUDENT_POOL
    )
    used = await session.execute(
        select(func.coalesce(func.sum(JSearchCall.credits), 0)).where(
            JSearchCall.created_at >= month_start(now), feed
        )
    )
    return int(used.scalar_one())


@dataclass
class Usage:
    used: int
    limit: int
    key_set: bool
    since: datetime

    @property
    def left(self) -> int:
        return max(0, self.limit - self.used)


async def usage(session: AsyncSession, settings: Settings) -> Usage:
    return Usage(
        used=await credits_used(session),
        limit=settings.jsearch_monthly_credits,
        key_set=bool(settings.jsearch_api_key and settings.jsearch_api_key.get_secret_value()),
        since=month_start(),
    )


async def recent_calls(session: AsyncSession, limit: int = 20) -> list[JSearchCall]:
    """The latest real calls, newest first (`make global-search`)."""
    rows = await session.execute(
        select(JSearchCall).order_by(JSearchCall.created_at.desc()).limit(limit)
    )
    return list(rows.scalars())


def planned_credits(company: Company) -> int:
    """The most one run can cost."""
    return len(company.queries or ()) * (company.pages_per_query or 1)


def _same_job(p: Posting) -> tuple[str, str]:
    """One job posted on several boards has a different job_uid on each (seen: the same
    "Management Trainee - MBA Fresher HR BFSI" 4 times in one page); employer + title
    tells them apart."""
    return jsearch.words(p.employer), jsearch.words(p.title)


@dataclass
class _Query:
    query: str
    pages: int = 0  # pages read (called or cached)
    called: int = 0
    cached: int = 0
    jobs: int = 0  # kept (in the region, with a link and a real employer)
    left_out: int = 0  # in the answer but not kept (see jsearch.parse)
    undated: int = 0  # kept, dated by when the answer came (the API sent no date)
    duplicates: int = 0  # the same employer and title as a job found earlier in the run
    date_posted: str = ""
    error: str | None = None


@dataclass
class FeedResult:
    postings: list[Posting]  # posted since `since`, one per job, newest first
    calls: int  # real calls made (cached pages make none)
    # For opening_fetches.notes: calls, credits, cached_pages, credits_used_month,
    # credits_limit, stopped (why it stopped early) and, per query, what it did.
    notes: dict[str, Any]


@dataclass
class _Run:
    postings: list[Posting] = field(default_factory=list)
    calls: int = 0
    credits: int = 0
    cached: int = 0
    queries: list[_Query] = field(default_factory=list)
    seen: set[tuple[str, str]] = field(default_factory=set)  # _same_job of each kept
    stopped: str | None = None  # why it stopped early: over_budget, an error code


class JSearchFeed:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: httpx.AsyncClient,
        pool: str = PLATFORM_POOL,
    ) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._client = client
        self._pool = pool

    def _limit(self) -> int:
        if self._pool == STUDENT_POOL:
            return self._settings.student_search_monthly_credits
        return self._settings.jsearch_monthly_credits

    # ------------------------------------------------------------------ the run

    async def fetch(
        self,
        company: Company,
        region: Region,
        *,
        since: datetime,
        trigger: str = "sync",
        sync_id: UUID | None = None,
        queries: tuple[str, ...] | None = None,
        pages: int | None = None,
    ) -> FeedResult:
        """Every page of every query (from the cache where fresh). Raises FeedSkippedError
        when nothing could be read (no key, no credits) and SourceError when every call
        failed."""
        key = self._settings.jsearch_api_key
        if key is None or not key.get_secret_value():
            raise FeedSkippedError("no_api_key", "JSEARCH_API_KEY is not set")
        run = _Run()
        per_query = pages or company.pages_per_query or 1
        for query in queries or company.queries or ():
            q = _Query(query)
            run.queries.append(q)
            await self._query(company, region, q, per_query, run, trigger, sync_id)
            if run.stopped:
                break
        if not run.postings and run.cached == 0 and run.stopped:
            if run.stopped == "over_budget" and run.calls == 0:
                raise FeedSkippedError("over_budget", "No Global search credits left this month")
            if run.stopped != "over_budget":
                raise SourceError(run.stopped, "Global search answered with an error")
        seen: dict[str, Posting] = {}
        for p in run.postings:
            if p.posted_at >= since and p.external_id not in seen:
                seen[p.external_id] = p
        postings = sorted(seen.values(), key=lambda p: p.posted_at, reverse=True)
        async with self._sessionmaker() as session:
            used = await credits_used(session, pool=self._pool)
        notes = {
            "calls": run.calls,
            "credits": run.credits,
            "cached_pages": run.cached,
            "credits_used_month": used,
            "credits_limit": self._limit(),
            "pool": self._pool,
            "stopped": run.stopped,
            "queries": [q.__dict__ for q in run.queries],
        }
        return FeedResult(postings, run.calls, notes)

    async def _query(
        self,
        company: Company,
        region: Region,
        q: _Query,
        pages: int,
        run: _Run,
        trigger: str,
        sync_id: UUID | None,
    ) -> None:
        q.date_posted = await self._date_posted(company, region, q.query)
        cursor: str | None = None
        for page in range(1, pages + 1):
            params = jsearch.search_params(company, q.query, q.date_posted, region)
            if page > 1:
                if cursor is None:
                    return
                params["cursor"] = cursor
            ck = jsearch.cache_key(params, page)
            hit = await self._cached(ck)
            if hit is not None:
                run.cached += 1
                q.cached += 1
            else:
                called_at = datetime.now(UTC)
                answer = await self._call(company, q, page, params, ck, run, trigger, sync_id)
                if answer is None:  # over budget or an error: run.stopped / q.error say which
                    return
                hit = (answer, called_at)
            data, answered_at = hit
            q.pages += 1
            try:
                found, cursor = jsearch.parse(data, region, answered_at)
            except ValueError:
                q.error = "bad_response"
                return
            jobs = len(((data.get("data") or {}).get("jobs")) or [])
            q.jobs += len(found)
            q.left_out += jobs - len(found)
            q.undated += sum(1 for p in found if not jsearch.dated(p.raw or {}))
            for p in found:
                same = _same_job(p)
                if same in run.seen:
                    q.duplicates += 1
                else:
                    run.seen.add(same)
                    run.postings.append(p)
            if jobs < jsearch.PAGE_SIZE:  # the last page: another would be empty
                return

    async def is_cached(self, company: Company, region: Region, query: str) -> bool:
        """The first page of this query would come from the cache (costs nothing)."""
        date_posted = await self._date_posted(company, region, query)
        params = jsearch.search_params(company, query, date_posted, region)
        return await self._cached(jsearch.cache_key(params, 1)) is not None

    async def _date_posted(self, company: Company, region: Region, query: str) -> str:
        """`3days` when this query's first page was called in the last RECENT_HOURS (what
        is older is stored already), else as wide as the openings window."""
        days = self._settings.openings_max_age_days
        windows = ((1, "today"), (3, "3days"), (7, "week"), (999, "month"))
        widest = next(w for d, w in windows if days <= d)
        if widest in ("today", "3days"):
            return widest
        ck = jsearch.cache_key(jsearch.search_params(company, query, widest, region), 1)
        async with self._sessionmaker() as session:
            last = (
                await session.execute(
                    select(func.max(JSearchCall.created_at)).where(
                        JSearchCall.cache_key == ck, JSearchCall.status == "ok"
                    )
                )
            ).scalar_one()
        if last is not None and last > datetime.now(UTC) - timedelta(hours=RECENT_HOURS):
            return "3days"
        return widest

    async def _cached(self, ck: str) -> tuple[dict[str, Any], datetime] | None:
        """The stored answer and when it came, while fresh."""
        hours = self._settings.jsearch_cache_hours
        if hours <= 0:
            return None
        async with self._sessionmaker() as session:
            row = (
                await session.execute(
                    select(JSearchCall.response, JSearchCall.created_at)
                    .where(
                        JSearchCall.cache_key == ck,
                        JSearchCall.status == "ok",
                        JSearchCall.response.is_not(None),
                        JSearchCall.created_at >= datetime.now(UTC) - timedelta(hours=hours),
                    )
                    .order_by(JSearchCall.created_at.desc())
                    .limit(1)
                )
            ).one_or_none()
        return (row.response, row.created_at) if row is not None else None

    async def _reserve(
        self,
        company: Company,
        q: _Query,
        page: int,
        params: dict[str, str],
        ck: str,
        trigger: str,
        sync_id: UUID | None,
    ) -> UUID | None:
        """A ledger row with 1 credit held, or None when that would pass the limit."""
        async with self._sessionmaker() as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _BUDGET_LOCK})
            if await credits_used(session, pool=self._pool) + 1 > self._limit():
                await session.commit()
                return None
            row = JSearchCall(
                feed_key=STUDENT_POOL if self._pool == STUDENT_POOL else company.key,
                sync_id=sync_id,
                trigger=trigger,
                query=q.query,
                page=page,
                cache_key=ck,
                params=params,
                status="calling",
                credits=1,
                duration_ms=0,
            )
            session.add(row)
            await session.commit()
            return row.id

    async def _call(
        self,
        company: Company,
        q: _Query,
        page: int,
        params: dict[str, str],
        ck: str,
        run: _Run,
        trigger: str,
        sync_id: UUID | None,
    ) -> dict[str, Any] | None:
        call_id = await self._reserve(company, q, page, params, ck, trigger, sync_id)
        if call_id is None:
            run.stopped = "over_budget"
            return None
        key = self._settings.jsearch_api_key
        if key is None:  # checked in fetch
            raise FeedSkippedError("no_api_key")
        started = time.perf_counter()
        status, credits, data = "ok", 1, None
        error: str | None = None  # what the API said when it refused (no key in it)
        try:
            res = await self._client.get(
                f"{self._settings.jsearch_base_url.rstrip('/')}/search-v2",
                params=params,
                headers={
                    "x-api-key": key.get_secret_value(),
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json",
                },
            )
            billed = res.headers.get("x-rapidapi-billing")
            if res.status_code >= 400:
                status = "rate_limited" if res.status_code == 429 else f"http_{res.status_code}"
                error = res.text[:500]
                credits = (
                    jsearch.credits_charged(billed)
                    if billed
                    else (0 if res.status_code in _NOT_CHARGED else 1)
                )
            else:
                credits = jsearch.credits_charged(billed)
                try:
                    data = res.json()
                except ValueError:
                    status, error = "bad_response", res.text[:500]
                if data is not None and not isinstance(data, dict):
                    status, data, error = "bad_response", None, res.text[:500]
        except httpx.TimeoutException:
            # It may have been charged: the credit stays held.
            status, error = "timeout", f"no answer in {self._client.timeout.read}s"
        except httpx.HTTPError as exc:
            status, error = "network", type(exc).__name__
        jobs = len(((data or {}).get("data") or {}).get("jobs") or []) if data else 0
        async with self._sessionmaker() as session:
            await session.execute(
                update(JSearchCall)
                .where(JSearchCall.id == call_id)
                .values(
                    status=status,
                    credits=credits,
                    jobs=jobs,
                    duration_ms=elapsed_ms(started),
                    # ok: the answer (the cache reads it); else what went wrong.
                    response=data if status == "ok" else {"error": error},
                )
            )
            await session.commit()
        run.calls += 1
        run.credits += credits
        q.called += 1
        log.info(
            "jsearch_called",
            feed=company.key,
            query=q.query,
            page=page,
            status=status,
            credits=credits,
            jobs=jobs,
        )
        if status != "ok":
            log.warning("jsearch_call_failed", feed=company.key, status=status, error=error)
            q.error = status
            # A refused key or rate limit will refuse the rest too: stop the run.
            run.stopped = status
            return None
        return data
