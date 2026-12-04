"""The openings company list: each company's careers page, when it was last read, how
long that took and what came back; admins add, edit, test and re-check companies
(docs/adr/0013). Every account sees the same list; only admins change it (the API
checks the role; this module records who changed what)."""

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.call_context import calls_for
from app.core.config import Settings
from app.core.errors import AppError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.core.timing import elapsed_ms
from app.db.models import Opening, OpeningCompany, OpeningFetch, OpeningSync, User
from app.openings import careers, sources
from app.openings.config import SOURCES, Company
from app.openings.text import slug
from app.repositories import opening_companies as companies_repo
from app.schemas.openings import (
    CompanyCreate,
    CompanyDetail,
    CompanyFields,
    CompanyList,
    CompanyRow,
    DetectResult,
    FetchSummary,
    SyncRun,
    TestResult,
    TestSample,
)
from app.services import openings_service

log = get_logger(__name__)

HISTORY = 20
_IDENTIFIERS = ("board", "tenant", "pod", "site", "host")
# Global search's settings (global_search_service): passed through validate() as given.
_JSEARCH = ("queries", "pages_per_query", "every_hours")


class CompanyKeyTakenError(AppError):
    code = "COMPANY_KEY_TAKEN"
    http_status = 409


# ---------------------------------------------------------------- shaping


def summary(f: OpeningFetch, trigger: str) -> FetchSummary:
    notes = f.notes or {}
    return FetchSummary(
        at=f.created_at,
        trigger=trigger,
        status=f.status,
        found=f.found,
        added=f.added,
        closed=f.closed,
        complete=f.complete,
        requests=f.requests,
        duration_ms=f.duration_ms,
        details=notes.get("details"),
        details_ms=notes.get("details_ms"),
        error_code=f.error_code,
        error_message=f.error_message,
        credits=notes.get("credits"),
        cached_pages=notes.get("cached_pages"),
    )


def trigger_label(sync: OpeningSync) -> str:
    """A one-company run started by a person is a "check"; the schedule's is "auto"."""
    return "check" if sync.company_key and sync.trigger != "auto" else sync.trigger


def _fields(row: OpeningCompany) -> CompanyFields:
    settings = dict(row.settings or {})
    return CompanyFields(
        name=row.name,
        sector=row.sector,
        source=row.source,
        enabled=row.enabled,
        careers_url=row.careers_url,
        notes=row.notes,
        board=settings.get("board"),
        tenant=settings.get("tenant"),
        pod=settings.get("pod"),
        site=settings.get("site"),
        host=settings.get("host"),
        keywords=list(settings["keywords"]) if settings.get("keywords") else None,
        max_openings=settings.get("max_openings"),
        max_pages=settings.get("max_pages"),
        assume_region=bool(settings.get("assume_region")),
    )


def _careers_url(row: OpeningCompany, company: Company | None) -> str:
    if row.careers_url:
        return row.careers_url
    return careers.careers_page(company) if company else ""


async def user_names(session: AsyncSession, ids: set[Any]) -> dict[Any, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = await session.execute(select(User.id, User.name).where(User.id.in_(ids)))
    return dict(rows.all())


async def open_counts(session: AsyncSession, settings: Settings) -> dict[str, int]:
    # The same "open" as the Openings list: still on the site and before its closing
    # date (a passed closing date closes it without a write), so the two counts agree.
    now = datetime.now(UTC)
    since = now - timedelta(days=settings.openings_max_age_days)
    # A Global search job counts for the feed that found it.
    key = func.coalesce(Opening.feed_key, Opening.company_key)
    rows = await session.execute(
        select(key, func.count())
        .where(
            Opening.closed_at.is_(None),
            or_(Opening.closes_at.is_(None), Opening.closes_at >= now),
            Opening.posted_at >= since,
        )
        .group_by(key)
    )
    return {k: int(n) for k, n in rows.all()}


async def recent_fetches(
    session: AsyncSession, key: str | None, per_company: int
) -> dict[str, list[tuple[OpeningFetch, OpeningSync]]]:
    """Each company's newest reads (with the sync they belong to), newest first."""
    ranked = (
        select(
            OpeningFetch.id,
            func.row_number()
            .over(partition_by=OpeningFetch.company_key, order_by=OpeningFetch.created_at.desc())
            .label("n"),
        )
        .where(OpeningFetch.company_key == key if key else true())
        .subquery()
    )
    rows = await session.execute(
        select(OpeningFetch, OpeningSync)
        .join(ranked, ranked.c.id == OpeningFetch.id)
        .join(OpeningSync, OpeningSync.id == OpeningFetch.sync_id)
        .where(ranked.c.n <= per_company)
        .order_by(OpeningFetch.created_at.desc())
    )
    out: dict[str, list[tuple[OpeningFetch, OpeningSync]]] = {}
    for fetch, sync in rows.all():
        out.setdefault(fetch.company_key, []).append((fetch, sync))
    return out


def _avg_ok(reads: list[tuple[OpeningFetch, OpeningSync]]) -> int | None:
    ok = [f.duration_ms for f, _ in reads if f.status == "ok"][:5]
    return round(sum(ok) / len(ok)) if ok else None


def _row(
    row: OpeningCompany,
    reads: list[tuple[OpeningFetch, OpeningSync]],
    open_count: int,
    names: dict[Any, str],
) -> dict[str, Any]:
    company = companies_repo.to_company(row)
    last = reads[0] if reads else None
    return {
        "key": row.key,
        "name": row.name,
        "sector": row.sector,
        "source": row.source,
        "enabled": row.enabled,
        "careers_url": _careers_url(row, company),
        "open_openings": open_count,
        "last": summary(last[0], trigger_label(last[1])) if last else None,
        "avg_duration_ms": _avg_ok(reads),
        "valid": company is not None,
        "updated_at": row.updated_at,
        "updated_by": names.get(row.updated_by),
    }


# ---------------------------------------------------------------- reading


def is_feed(row: OpeningCompany) -> bool:
    """Global search has its own page (global_search_service), not a place in this list."""
    return row.source == openings_service.JSEARCH


async def list_companies(session: AsyncSession, settings: Settings, user: User) -> CompanyList:
    rows = [r for r in await companies_repo.rows(session, settings) if not is_feed(r)]
    reads = await recent_fetches(session, None, 5)
    counts = await open_counts(session, settings)
    syncs = list(
        (
            await session.execute(
                select(OpeningSync).order_by(OpeningSync.started_at.desc()).limit(10)
            )
        ).scalars()
    )
    names = await user_names(session, {r.updated_by for r in rows} | {s.started_by for s in syncs})
    company_names = {r.key: r.name for r in rows}
    return CompanyList(
        companies=[
            CompanyRow(**_row(r, reads.get(r.key, []), counts.get(r.key, 0), names)) for r in rows
        ],
        enabled=sum(r.enabled for r in rows),
        syncs=[
            SyncRun(
                id=s.id,
                status=s.status,
                trigger=trigger_label(s),
                company=company_names.get(s.company_key, s.company_key) if s.company_key else None,
                started_at=s.started_at,
                duration_ms=s.duration_ms,
                companies=s.companies,
                companies_failed=s.companies_failed,
                seen=s.seen,
                added=s.added,
                closed=s.closed,
                requests=s.requests,
                started_by=names.get(s.started_by),
            )
            for s in syncs
        ],
        running=any(s.status == "running" for s in syncs),
        can_edit=user.role == "admin",
        sources=[s for s in SOURCES if s != openings_service.JSEARCH],
        sectors=sorted({r.sector for r in rows}),
        max_age_days=settings.openings_max_age_days,
    )


async def _get_row(session: AsyncSession, settings: Settings, key: str) -> OpeningCompany:
    await companies_repo.ensure_seeded(session, settings)
    row = await companies_repo.get_row(session, key)
    if row is None or is_feed(row):
        raise NotFoundError("Company not found")
    return row


async def company_detail(
    session: AsyncSession, settings: Settings, user: User, key: str
) -> CompanyDetail:
    row = await _get_row(session, settings, key)
    reads = (await recent_fetches(session, key, HISTORY)).get(key, [])
    counts = await open_counts(session, settings)
    names = await user_names(session, {row.updated_by})
    return CompanyDetail(
        **_row(row, reads, counts.get(key, 0), names),
        fields=_fields(row),
        history=[summary(f, trigger_label(s)) for f, s in reads],
        notes=row.notes,
        created_at=row.created_at,
        can_edit=user.role == "admin",
    )


# ---------------------------------------------------------------- changing (admin)


def _clean(fields: CompanyFields) -> dict[str, Any]:
    """Only what the source uses, trimmed (an admin may have filled other boxes first)."""
    data = fields.model_dump()
    for k in (*_IDENTIFIERS, "careers_url", "notes"):
        data[k] = (data[k] or "").strip() or None
    if data["host"]:
        data["host"] = data["host"].lower().removeprefix("https://").removeprefix("http://")
        data["host"] = data["host"].split("/")[0]
    keywords = [k.strip() for k in data.get("keywords") or [] if k is not None]
    data["keywords"] = keywords or None
    needed = {
        "greenhouse": {"board"},
        "lever": {"board", "host"},
        "ashby": {"board"},
        "smartrecruiters": {"board"},
        "workday": {"tenant", "pod", "site"},
        "oracle": {"host", "site"},
        "amazon": set(),
        "successfactors": {"host", "keywords", "assume_region"},
    }.get(data["source"], set())
    for k in (*_IDENTIFIERS, "keywords", "assume_region"):
        if k not in needed:
            data[k] = None if k != "assume_region" else False
    if data["source"] == "successfactors" and data["keywords"] is None:
        data["keywords"] = [""]  # the feed's newest items, whatever they are
    if data["source"] != "workday":
        data["max_pages"] = None
    return data


def validate(key: str, data: dict[str, Any], *, feed: bool = False) -> Company:
    """The connectors' Company from cleaned form data, or 422 naming each problem.
    `feed`: a Global search feed (only global_search_service makes one)."""
    if (data["source"] == openings_service.JSEARCH) != feed:
        raise ValidationFailedError(
            "Global search is set up on its own page, not as a company"
            if not feed
            else "Not a Global search"
        )
    try:
        return Company(
            key=key,
            name=data["name"].strip(),
            sector=data["sector"].strip(),
            source=data["source"],
            enabled=data["enabled"],
            **{
                k: data[k]
                for k in (
                    *_IDENTIFIERS,
                    "keywords",
                    "max_openings",
                    "max_pages",
                    "assume_region",
                    *_JSEARCH,
                )
                if data.get(k) not in (None, False)
            },
        )
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'company'}: {e['msg']}" for e in error.errors()
        )
        raise ValidationFailedError(problems.replace("Value error, ", "")) from error


async def create(
    session: AsyncSession, settings: Settings, user: User, body: CompanyCreate
) -> CompanyDetail:
    await companies_repo.ensure_seeded(session, settings)
    data = _clean(body)
    key = slug(body.key or body.name)
    company = validate(key, data)
    if await companies_repo.get_row(session, key) is not None:
        raise CompanyKeyTakenError(f"A company with the key “{key}” exists already")
    session.add(
        OpeningCompany(
            key=key,
            name=company.name,
            sector=company.sector,
            source=company.source,
            settings=careers.company_settings(company),
            careers_url=data["careers_url"],
            enabled=company.enabled,
            notes=data["notes"],
            created_by=user.id,
            updated_by=user.id,
        )
    )
    await session.commit()
    log.info("opening_company_added", key=key, by=str(user.id))
    return await company_detail(session, settings, user, key)


async def update(
    session: AsyncSession, settings: Settings, user: User, key: str, body: CompanyFields
) -> CompanyDetail:
    row = await _get_row(session, settings, key)
    data = _clean(body)
    company = validate(key, data)
    row.name, row.sector, row.source = company.name, company.sector, company.source
    row.settings = careers.company_settings(company)
    row.enabled = company.enabled
    row.careers_url, row.notes = data["careers_url"], data["notes"]
    row.updated_by = user.id
    await session.commit()
    log.info("opening_company_changed", key=key, by=str(user.id), enabled=row.enabled)
    return await company_detail(session, settings, user, key)


async def detect(session: AsyncSession, settings: Settings, url: str) -> DetectResult:
    found = careers.detect(url)
    if found is None:
        raise ValidationFailedError(
            "That isn't a careers-site address we can read. Paste the page that lists the "
            "company's jobs (e.g. jobs.lever.co/acme or acme.wd5.myworkdayjobs.com/Careers)."
        )
    # Name and sector are left for the admin to fill in (blank, so not validated here).
    fields = CompanyFields.model_construct(
        name="", sector="", source=found.source, **found.settings
    )
    existing = None
    for row in await companies_repo.rows(session, settings):
        stored = row.settings or {}
        if row.source == found.source and all(
            stored.get(k) == v for k, v in found.settings.items() if k in _IDENTIFIERS
        ):
            existing = row.key
            break
    return DetectResult(source=found.source, fields=fields, note=found.note, existing=existing)


async def try_settings(settings: Settings, body: CompanyFields) -> TestResult:
    """Read the careers site with these settings now, without saving anything: how many
    recent openings in the region, how long it took, and a few of them to eyeball."""
    company = validate("test", _clean(body))
    region = openings_service.load_config(settings).companies.region
    now = datetime.now(UTC)
    window = sources.Window(
        now=now,
        since=now - timedelta(days=settings.openings_max_age_days),
        cap=settings.openings_max_per_company,
        region=region,
    )
    started = time.perf_counter()
    async with openings_service.make_http(settings) as client:
        http = sources.PoliteClient(client, settings.openings_request_gap_seconds)
        try:
            with calls_for("company_test", extra={"company": company.key}):
                fetched = await sources.fetch(company, http, window)
        except sources.SourceError as error:
            return TestResult(
                ok=False,
                found=0,
                complete=False,
                requests=http.requests,
                duration_ms=elapsed_ms(started),
                error_code=error.code,
                error_message=error.message or None,
                sample=[],
            )
    return TestResult(
        ok=True,
        found=len(fetched.postings),
        complete=fetched.complete,
        requests=http.requests,
        duration_ms=elapsed_ms(started),
        error_code=None,
        error_message=None,
        sample=[
            TestSample(title=p.title, location=p.location, posted_at=p.posted_at, url=p.url)
            for p in fetched.postings[:5]
        ],
    )


async def check_now(session: AsyncSession, settings: Settings, user: User, key: str) -> None:
    """Read just this company now, in the background, like a sync would."""
    await start_check(session, settings, user, await _get_row(session, settings, key))


async def start_check(
    session: AsyncSession, settings: Settings, user: User, row: OpeningCompany
) -> None:
    key = row.key
    if companies_repo.to_company(row) is None:
        raise ValidationFailedError(
            "This company's settings don't pass the checks; edit them first"
        )
    sync = await openings_service.start_sync(
        session, settings, trigger="api", user=user, company_key=key
    )
    openings_service.launch(settings, sync.id)
