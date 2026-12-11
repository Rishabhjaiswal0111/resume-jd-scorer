"""Global search settings and runs (docs/adr/0017): its own page, apart from the
company list. Stored as the one `opening_companies` row with source "jsearch", so syncs,
the schedule, run history and timings treat it like any other source."""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.call_context import calls_for
from app.core.config import Settings
from app.core.errors import ValidationFailedError
from app.core.logging import get_logger
from app.core.timing import elapsed_ms
from app.db.models import OpeningCompany, OpeningFetch, User
from app.db.session import get_sessionmaker
from app.openings import jsearch, sources
from app.openings.careers import company_settings
from app.openings.config import Company
from app.repositories import opening_companies as companies_repo
from app.schemas.openings import (
    CreditUsage,
    GlobalSearchDetail,
    GlobalSearchFields,
    TestResult,
    TestSample,
)
from app.services import jsearch_service, openings_service
from app.services import opening_companies_service as companies

log = get_logger(__name__)

FEED_KEY = "global-search"
DEFAULT = GlobalSearchFields(queries=list(jsearch.DEFAULT_QUERIES))


async def feed_row(session: AsyncSession, settings: Settings) -> OpeningCompany:
    """The feed's row; made with the defaults if the list has none (e.g. removed by hand)."""
    for row in await companies_repo.rows(session, settings):
        if row.source == openings_service.JSEARCH:
            return row
    row = OpeningCompany(
        key=FEED_KEY,
        name=jsearch.SECTOR,
        sector=jsearch.SECTOR,
        source=openings_service.JSEARCH,
        settings=_settings(DEFAULT),
        enabled=DEFAULT.enabled,
    )
    session.add(row)
    await session.commit()
    return row


def fields_of(row: OpeningCompany) -> GlobalSearchFields:
    s: dict[str, Any] = dict(row.settings or {})
    return GlobalSearchFields(
        enabled=row.enabled,
        queries=list(s.get("queries") or DEFAULT.queries),
        pages_per_query=s.get("pages_per_query") or 1,
        every_hours=s.get("every_hours") or jsearch.EVERY_HOURS,
    )


def _clean(body: GlobalSearchFields) -> GlobalSearchFields:
    """Searches trimmed, blank and repeated ones dropped."""
    queries = list(dict.fromkeys(" ".join(q.split()) for q in body.queries if q.strip()))
    if not queries:
        raise ValidationFailedError("Add at least one search")
    if any(len(q) > 200 for q in queries):
        raise ValidationFailedError("A search can be at most 200 characters")
    return body.model_copy(update={"queries": queries})


def _settings(f: GlobalSearchFields) -> dict[str, Any]:
    return company_settings(_company(FEED_KEY, f))


def feed_company(row: OpeningCompany) -> Company:
    """The feed as the connectors' Company (students' own searches store under it)."""
    return _company(row.key, fields_of(row))


def _company(key: str, f: GlobalSearchFields) -> Company:
    """As the connectors' Company (checked by its validators)."""
    return companies.validate(
        key,
        {
            "name": jsearch.SECTOR,
            "sector": jsearch.SECTOR,
            "source": openings_service.JSEARCH,
            "enabled": f.enabled,
            "queries": f.queries,
            "pages_per_query": f.pages_per_query,
            "every_hours": f.every_hours,
        },
        feed=True,
    )


async def credit_usage(
    session: AsyncSession, settings: Settings, row: OpeningCompany
) -> CreditUsage:
    """Credits this month, the most one run costs, and when the schedule runs it next."""
    use = await jsearch_service.usage(session, settings)
    out = CreditUsage(
        used=use.used,
        limit=use.limit,
        left=use.left,
        since=use.since,
        key_set=use.key_set,
        cache_hours=settings.jsearch_cache_hours,
    )
    company = companies_repo.to_company(row)
    if company is None:
        return out
    out.planned = jsearch_service.planned_credits(company)
    if company.enabled:
        last = (
            await session.execute(
                select(func.max(OpeningFetch.created_at)).where(
                    OpeningFetch.company_key == company.key
                )
            )
        ).scalar_one()
        now = datetime.now(UTC)
        every = timedelta(hours=company.every_hours or jsearch.EVERY_HOURS)
        out.next_run_at = max(last + every, now) if last else now
    return out


async def detail(session: AsyncSession, settings: Settings, user: User) -> GlobalSearchDetail:
    row = await feed_row(session, settings)
    reads = (await companies.recent_fetches(session, row.key, companies.HISTORY)).get(row.key, [])
    counts = await companies.open_counts(session, settings)
    names = await companies.user_names(session, {row.updated_by})
    history = [companies.summary(f, companies.trigger_label(s)) for f, s in reads]
    return GlobalSearchDetail(
        fields=fields_of(row),
        open_openings=counts.get(row.key, 0),
        last=history[0] if history else None,
        history=history,
        credits=await credit_usage(session, settings, row),
        can_edit=user.role == "admin",
        max_age_days=settings.openings_max_age_days,
        updated_at=row.updated_at,
        updated_by=names.get(row.updated_by),
    )


async def update(
    session: AsyncSession, settings: Settings, user: User, body: GlobalSearchFields
) -> GlobalSearchDetail:
    row = await feed_row(session, settings)
    fields = _clean(body)
    row.settings = company_settings(_company(row.key, fields))
    row.enabled = fields.enabled
    row.updated_by = user.id
    await session.commit()
    log.info("global_search_changed", by=str(user.id), queries=len(fields.queries))
    return await detail(session, settings, user)


async def try_searches(settings: Settings, body: GlobalSearchFields) -> TestResult:
    """The first search, first page, saving no openings: at most 1 credit, none if it ran
    recently (the cache). Recorded in jsearch_calls with trigger "test"."""
    company = _company("test", _clean(body))
    region = openings_service.load_config(settings).companies.region
    since = datetime.now(UTC) - timedelta(days=settings.openings_max_age_days)
    started = time.perf_counter()
    async with openings_service.make_http(settings) as client:
        feed = jsearch_service.JSearchFeed(settings, get_sessionmaker(), client)
        try:
            with calls_for("company_test", extra={"company": FEED_KEY}):
                found = await feed.fetch(
                    company,
                    region,
                    since=since,
                    trigger="test",
                    queries=(company.queries or ())[:1],
                    pages=1,
                )
        except sources.SourceError as error:
            return TestResult(
                ok=False,
                found=0,
                complete=False,
                requests=0,
                duration_ms=elapsed_ms(started),
                error_code=error.code,
                error_message=error.message or None,
                sample=[],
            )
    return TestResult(
        ok=True,
        found=len(found.postings),
        complete=False,
        requests=found.calls,
        duration_ms=elapsed_ms(started),
        error_code=None,
        error_message=None,
        sample=[
            TestSample(
                title=f"{p.title} · {p.employer}",
                location=p.location,
                posted_at=p.posted_at,
                url=p.url,
            )
            for p in found.postings[:5]
        ],
    )


async def check_now(session: AsyncSession, settings: Settings, user: User) -> None:
    """Run it now in the background (the schedule is ignored; the cache and limit aren't)."""
    await companies.start_check(session, settings, user, await feed_row(session, settings))
