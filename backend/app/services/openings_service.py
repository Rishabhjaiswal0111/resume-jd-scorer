"""Job openings: gather them from careers sites, list and filter them, share the good
ones on a board candidates open by link, and turn one into a job (docs/adr/0012).

A sync reads every enabled company in companies.toml (a few at a time, politely), keeps
only openings in the region posted in the last `openings_max_age_days`, sorts each into a
role family / track / seniority (roles.toml) and upserts it. No DB transaction is open
while a careers site is being read: each company's rows are written after its fetch, in
their own short transaction. Each company's duration, request count and outcome are kept
in opening_fetches (make timings).
"""

import asyncio
import contextlib
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy import (
    ColumnElement,
    and_,
    any_,
    case,
    delete,
    func,
    literal,
    literal_column,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.call_context import calls_for
from app.core.config import Settings
from app.core.errors import (
    ForbiddenError,
    NotFoundError,
    OpeningClosedError,
    OpeningsSyncRunningError,
    OpeningsSyncTooSoonError,
    ValidationFailedError,
)
from app.core.http_trace import traced_client
from app.core.logging import get_logger
from app.core.timing import elapsed_ms
from app.db.models import (
    Job,
    Opening,
    OpeningBoard,
    OpeningFetch,
    OpeningShare,
    OpeningSync,
    User,
)
from app.db.session import get_sessionmaker
from app.openings import config as openings_config
from app.openings import normalize, sources
from app.openings.classify import classify
from app.openings.config import Company, OpeningsConfig, Region, RolesFile
from app.openings.text import http_url, parse_closing, slug
from app.repositories import opening_companies as companies_repo
from app.schemas.openings import (
    BoardInfo,
    BoardOpening,
    BoardOpeningDetail,
    BoardView,
    FacetOption,
    OpeningCreate,
    OpeningDetail,
    OpeningFacets,
    OpeningInput,
    OpeningItem,
    OpeningList,
    SyncCompany,
    SyncStatus,
)
from app.services import job_service
from app.storage.base import Storage

log = get_logger(__name__)

DEFAULT_BOARD_TITLE = "Job openings for you"
PAGE_MAX = 100
_SYNC_LOCK = 7_211_002  # pg advisory lock: one "start a sync" decision at a time


def load_config(settings: Settings) -> OpeningsConfig:
    return openings_config.current(settings.openings_companies_file, settings.openings_roles_file)


def make_http(settings: Settings) -> httpx.AsyncClient:
    """The client syncs and description fetches use (tests replace this). Every request is
    recorded with who and why (api_calls, ADR-0011)."""
    return traced_client(timeout=settings.openings_timeout_seconds, follow_redirects=True)


# ====================================================================== sync


async def latest_sync(session: AsyncSession) -> OpeningSync | None:
    """The latest full sync (a one-company "Check now" is not one)."""
    return (
        await session.execute(
            select(OpeningSync)
            .where(OpeningSync.company_key.is_(None))
            .order_by(OpeningSync.started_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def start_sync(
    session: AsyncSession,
    settings: Settings,
    *,
    trigger: str,
    user: User | None = None,
    company_key: str | None = None,
) -> OpeningSync:
    """Record a new running sync (of every enabled company, or of `company_key` only), or
    refuse: one runs already (a stale one - the process died - is marked failed first),
    or a person asked for a full sync again too soon."""
    await session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SYNC_LOCK})
    now = datetime.now(UTC)
    stale = timedelta(minutes=settings.openings_sync_stale_minutes)
    running = (
        await session.execute(select(OpeningSync).where(OpeningSync.status == "running"))
    ).scalars()
    for sync in running:
        if sync.started_at > now - stale:
            raise OpeningsSyncRunningError("Openings are being gathered right now")
        sync.status, sync.finished_at = "failed", now
        sync.error_message = "Interrupted (the server stopped while gathering)"
    last = await latest_sync(session)
    if trigger == "api" and company_key is None and last is not None and last.status != "running":
        allowed = _next_allowed(settings, last)
        if allowed is not None and allowed > now:
            raise OpeningsSyncTooSoonError(
                "Openings were gathered moments ago",
                details={"next_allowed_at": allowed.isoformat()},
            )
    new = OpeningSync(
        status="running",
        trigger=trigger,
        started_by=user.id if user else None,
        company_key=company_key,
        max_age_days=settings.openings_max_age_days,
        started_at=now,
    )
    session.add(new)
    await session.commit()
    return new


def _next_allowed(settings: Settings, last: OpeningSync | None) -> datetime | None:
    if last is None or last.status == "running":
        return None
    return last.started_at + timedelta(minutes=settings.openings_min_sync_minutes)


@dataclass
class _CompanyResult:
    found: int = 0
    added: int = 0
    closed: int = 0
    requests: int = 0
    failed: bool = False


class OpeningsSyncer:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._http = http

    async def run(self, sync_id: UUID) -> None:
        async with self._sessionmaker() as session:
            sync = await session.get(OpeningSync, sync_id)
            started_by, how = (sync.started_by, sync.trigger) if sync else (None, "unknown")
            await session.commit()
        # Every careers-site request is recorded as this sync's, for whoever started it.
        with calls_for(
            "openings_sync",
            user_id=started_by,
            origin=f"openings:{how}",
            extra={"opening_sync_id": sync_id},
        ):
            await self._run(sync_id)

    async def _run(self, sync_id: UUID) -> None:
        started = time.perf_counter()
        try:
            # Read fresh: an edit to the rules file or the company list applies at once.
            cfg = openings_config.load(
                self._settings.openings_companies_file, self._settings.openings_roles_file
            )
            async with self._sessionmaker() as session:
                sync = await session.get(OpeningSync, sync_id)
                scope = sync.company_key if sync else None
                listed = await companies_repo.companies(session, self._settings)
            companies = [c for c in listed if (c.key == scope if scope else c.enabled)]
            # How many it will read, so progress ("34 of 70") shows while it runs.
            async with self._sessionmaker() as session:
                await session.execute(
                    update(OpeningSync)
                    .where(OpeningSync.id == sync_id)
                    .values(companies=len(companies))
                )
                await session.commit()
            now = datetime.now(UTC)
            window = sources.Window(
                now=now,
                since=now - timedelta(days=self._settings.openings_max_age_days),
                cap=self._settings.openings_max_per_company,
                region=cfg.companies.region,
            )
            general = asyncio.Semaphore(self._settings.openings_concurrency)
            workday = asyncio.Semaphore(self._settings.openings_workday_concurrency)
            http = self._http or make_http(self._settings)
            try:
                results = await asyncio.gather(
                    *(
                        self._company(
                            sync_id,
                            c,
                            window,
                            cfg.roles,
                            workday if c.source == "workday" else general,
                            http,
                        )
                        for c in companies
                    )
                )
            finally:
                if self._http is None:
                    await http.aclose()
            async with self._sessionmaker() as session:
                await session.execute(
                    update(OpeningSync)
                    .where(OpeningSync.id == sync_id)
                    .values(
                        status="done",
                        finished_at=datetime.now(UTC),
                        duration_ms=elapsed_ms(started),
                        companies=len(companies),
                        companies_failed=sum(r.failed for r in results),
                        seen=sum(r.found for r in results),
                        added=sum(r.added for r in results),
                        closed=sum(r.closed for r in results),
                        requests=sum(r.requests for r in results),
                    )
                )
                await session.commit()
            log.info(
                "openings_synced",
                sync_id=str(sync_id),
                companies=len(companies),
                failed=sum(r.failed for r in results),
                seen=sum(r.found for r in results),
                duration_ms=elapsed_ms(started),
            )
        except Exception as error:
            log.exception("openings_sync_failed", sync_id=str(sync_id))
            async with self._sessionmaker() as session:
                await session.execute(
                    update(OpeningSync)
                    .where(OpeningSync.id == sync_id)
                    .values(
                        status="failed",
                        finished_at=datetime.now(UTC),
                        duration_ms=elapsed_ms(started),
                        error_message=f"{type(error).__name__}: {error}"[:500],
                    )
                )
                await session.commit()
            raise

    async def _company(
        self,
        sync_id: UUID,
        company: Company,
        window: sources.Window,
        roles: RolesFile,
        gate: asyncio.Semaphore,
        client: httpx.AsyncClient,
    ) -> _CompanyResult:
        async with gate:
            started = time.perf_counter()
            http = sources.PoliteClient(client, self._settings.openings_request_gap_seconds)
            fetched: sources.Fetched | None = None
            error: tuple[str, str] | None = None
            try:
                fetched = await sources.fetch(company, http, window)
                if self._settings.openings_fetch_descriptions:
                    await self._add_descriptions(company, http, fetched)
            except sources.SourceError as exc:
                error = (exc.code, exc.message)
            except Exception as exc:  # a bug in one connector must not stop the rest
                log.exception("openings_company_failed", company=company.key)
                error = ("internal", f"{type(exc).__name__}: {exc}"[:300])
            fetch_ms = elapsed_ms(started)
            result = _CompanyResult(requests=http.requests, failed=fetched is None)
            async with self._sessionmaker() as session:
                if fetched is not None:
                    result.found = len(fetched.postings)
                    result.added, result.closed = await store(
                        session, company, fetched, roles, window
                    )
                session.add(
                    OpeningFetch(
                        sync_id=sync_id,
                        company_key=company.key,
                        source=company.source,
                        status="ok" if fetched is not None else "failed",
                        found=result.found,
                        added=result.added,
                        closed=result.closed,
                        complete=bool(fetched and fetched.complete),
                        requests=http.requests,
                        duration_ms=fetch_ms,
                        notes=(fetched.notes if fetched else {}),
                        error_code=error[0] if error else None,
                        error_message=(error[1] or None) if error else None,
                    )
                )
                await session.commit()
            return result

    async def _add_descriptions(
        self, company: Company, http: sources.PoliteClient, fetched: sources.Fetched
    ) -> None:
        """Read each new opening's own page where it has more than the list (the full
        description, closing date, exact posted date), so role and MBA filters work on
        every opening. Ones already read are skipped, so after the first sync only new
        openings cost a request. A run of failures (the site is pushing back) stops it
        for this sync."""
        wanted = [p for p in fetched.postings if p.detail_ref]
        if not wanted:
            return
        async with self._sessionmaker() as session:
            described = set(
                (
                    await session.execute(
                        select(Opening.external_id).where(
                            Opening.company_key == company.key,
                            Opening.external_id.in_([p.external_id for p in wanted]),
                            Opening.raw_detail.is_not(None),
                        )
                    )
                ).scalars()
            )
        todo = [p for p in wanted if p.external_id not in described]
        todo = todo[: self._settings.openings_descriptions_per_company]
        started = time.perf_counter()
        done: dict[str, sources.Posting] = {}
        failed = streak = 0
        for p in todo:
            try:
                detail = await sources.fetch_detail(company, http, p.detail_ref or "")
            except sources.SourceError:
                failed += 1
                streak += 1
                if streak >= 3:
                    break
                continue
            streak = 0
            if detail is not None:
                done[p.external_id] = sources.apply_detail(p, detail)
        fetched.postings = [done.get(p.external_id, p) for p in fetched.postings]
        fetched.notes.update(
            details=len(done),
            details_failed=failed,
            details_skipped=len(wanted) - len(todo),
            details_ms=elapsed_ms(started),
        )


def derive(opening: Opening, roles: RolesFile, region: Region) -> None:
    """Work out every derived field from what the site (or the team) said: the shown
    location and its cities, the job type, the role family, tracks, level and MBA mention.
    The one place these are set: sync, an opening's page being read, adding or editing by
    hand and `make openings-rederive` all call it, so they can't drift apart."""
    place = normalize.location(opening.location_raw, region)
    opening.location = place.display
    opening.cities = list(place.cities)
    c = classify(roles, opening.title, opening.department, opening.description)
    # The site didn't say what kind of job; an intern-level title does.
    opening.employment_type = normalize.job_type(opening.employment_type) or (
        "Internship" if c.seniority == "intern" else None
    )
    opening.role_family = c.role_family
    opening.tracks = list(c.tracks)
    opening.seniority = c.seniority
    opening.mentions_mba = c.mentions_mba


async def store(
    session: AsyncSession,
    company: Company,
    fetched: sources.Fetched,
    roles: RolesFile,
    window: sources.Window,
) -> tuple[int, int]:
    """Upsert one company's openings, then derive their shown fields; close the ones a
    complete read no longer shows. Returns (added, closed).

    One rule for what changes on a re-read: the list's fields are taken as they are now,
    except the ones the opening's own page gave (exact posted date, closing date, fuller
    location, job type, description, link). Those stay until the page is read again, so a
    list saying "Posted 3 Days Ago" never overwrites the page's exact date."""
    now = datetime.now(UTC)
    added = 0
    for p in fetched.postings:
        values: dict[str, Any] = {
            "company_key": company.key,
            "company": company.name,
            "sector": company.sector,
            "source": company.source,
            "external_id": p.external_id,
            "title": p.title or "Untitled opening",
            "location_raw": " ".join((p.location or "").split())[:500],
            "department": p.department,
            "employment_type": normalize.job_type(p.employment_type),
            "url": p.url,
            "posted_at": p.posted_at,
            "closes_at": p.closes_at,
            "description": p.description,
            "detail_ref": p.detail_ref,
            "raw": p.raw,
            "raw_detail": p.raw_detail,
            "description_fetched_at": now if p.description is not None else None,
            # Derived below (derive); placeholders satisfy NOT NULL on insert.
            "location": "",
            "role_family": roles.other.key,
            "tracks": [],
            "seniority": roles.seniority[-1].key,
            "first_seen_at": now,
            "last_seen_at": now,
            "closed_at": None,
            "closed_reason": None,
        }
        base = insert(Opening).values(**values)
        new = base.excluded
        # The row has the opening's page and this read doesn't: keep what the page said.
        page_kept = and_(new.raw_detail.is_(None), Opening.raw_detail.is_not(None))

        def page_wins(column: str, page_kept: Any = page_kept, new: Any = new) -> Any:
            return case((page_kept, getattr(Opening, column)), else_=getattr(new, column))

        stmt: Any = base.on_conflict_do_update(
            constraint="uq_openings_company_key_external_id",
            set_={
                "company": new.company,
                "sector": new.sector,
                "source": new.source,
                "title": new.title,
                "department": new.department,
                "detail_ref": new.detail_ref,
                "raw": new.raw,
                "raw_detail": func.coalesce(new.raw_detail, Opening.raw_detail),
                "posted_at": page_wins("posted_at"),
                "closes_at": page_wins("closes_at"),
                "location_raw": page_wins("location_raw"),
                "employment_type": func.coalesce(
                    page_wins("employment_type"), Opening.employment_type
                ),
                "url": page_wins("url"),
                "description": func.coalesce(page_wins("description"), Opening.description),
                "description_fetched_at": func.coalesce(
                    new.description_fetched_at, Opening.description_fetched_at
                ),
                "last_seen_at": new.last_seen_at,
                # On the site again: open again.
                "closed_at": None,
                "closed_reason": None,
                "updated_at": func.now(),
            },
        ).returning(literal_column("(xmax = 0)").label("inserted"))
        if (await session.execute(stmt)).scalar_one():
            added += 1

    if fetched.postings:
        rows = await session.execute(
            select(Opening).where(
                Opening.company_key == company.key,
                Opening.external_id.in_([p.external_id for p in fetched.postings]),
            )
        )
        for opening in rows.scalars():
            derive(opening, roles, window.region)
        await session.flush()

    closed = 0
    if fetched.complete:
        # Seen before, should have been in this read (still inside the window), but wasn't.
        res = await session.execute(
            update(Opening)
            .where(
                Opening.company_key == company.key,
                Opening.closed_at.is_(None),
                Opening.last_seen_at < now,
                Opening.posted_at >= window.since,
            )
            .values(closed_at=now, closed_reason="gone_from_site")
        )
        closed = res.rowcount or 0  # type: ignore[attr-defined]
    return added, closed


_RUNNING: set[asyncio.Task[None]] = set()


def launch(settings: Settings, sync_id: UUID) -> None:
    """Run a recorded sync in the background of this process."""

    async def go() -> None:
        with contextlib.suppress(Exception):  # already logged and recorded on the sync row
            await OpeningsSyncer(settings, get_sessionmaker()).run(sync_id)

    task = asyncio.create_task(go(), name=f"openings-sync-{sync_id}")
    _RUNNING.add(task)
    task.add_done_callback(_RUNNING.discard)


async def wait_for_background() -> None:
    """Tests: let background syncs finish."""
    while _RUNNING:
        await asyncio.gather(*list(_RUNNING), return_exceptions=True)


async def maybe_auto_sync(session: AsyncSession, settings: Settings) -> None:
    """Opening the page gathers again when the last gathering is old (or there was none)."""
    if not settings.openings_enabled or settings.openings_auto_sync_hours <= 0:
        return
    last = await latest_sync(session)
    age = timedelta(hours=settings.openings_auto_sync_hours)
    if last is not None and (last.status == "running" or last.started_at > datetime.now(UTC) - age):
        return
    try:
        sync = await start_sync(session, settings, trigger="auto")
    except (OpeningsSyncRunningError, OpeningsSyncTooSoonError):
        return
    launch(settings, sync.id)


async def sync_status(
    session: AsyncSession, settings: Settings, sync: OpeningSync | None = None, *, results: bool
) -> SyncStatus | None:
    sync = sync or await latest_sync(session)
    if sync is None:
        return None
    rows: list[SyncCompany] = []
    # Each company's read is recorded as it finishes: while running, that is the progress.
    done = (
        await session.execute(
            select(func.count()).select_from(OpeningFetch).where(OpeningFetch.sync_id == sync.id)
        )
    ).scalar_one()
    if results:
        names = await companies_repo.names(session, settings)
        fetches = (
            await session.execute(
                select(OpeningFetch)
                .where(OpeningFetch.sync_id == sync.id)
                .order_by(OpeningFetch.status.desc(), OpeningFetch.company_key)
            )
        ).scalars()
        rows = [
            SyncCompany(
                company_key=f.company_key,
                company=names.get(f.company_key, f.company_key),
                source=f.source,
                status=f.status,
                found=f.found,
                added=f.added,
                closed=f.closed,
                complete=f.complete,
                requests=f.requests,
                duration_ms=f.duration_ms,
                error_code=f.error_code,
            )
            for f in fetches
        ]
    return SyncStatus(
        id=sync.id,
        status=sync.status,
        trigger=sync.trigger,
        started_at=sync.started_at,
        finished_at=sync.finished_at,
        duration_ms=sync.duration_ms,
        max_age_days=sync.max_age_days,
        companies=sync.companies,
        companies_done=int(done),
        companies_failed=sync.companies_failed,
        seen=sync.seen,
        added=sync.added,
        closed=sync.closed,
        requests=sync.requests,
        next_allowed_at=_next_allowed(settings, sync),
        results=rows,
    )


# ====================================================================== listing


@dataclass(frozen=True)
class Filters:
    q: str = ""
    track: str | None = None
    family: str | None = None
    sector: str | None = None
    company: str | None = None
    city: str | None = None
    seniority: str | None = None
    mba: bool = False
    published: bool = False
    limit: int = 50
    offset: int = 0


async def get_or_create_board(session: AsyncSession, owner: User) -> OpeningBoard:
    board = (
        await session.execute(select(OpeningBoard).where(OpeningBoard.owner_id == owner.id))
    ).scalar_one_or_none()
    if board is not None:
        return board
    await session.execute(
        insert(OpeningBoard)
        .values(owner_id=owner.id, token=secrets.token_urlsafe(18), title=DEFAULT_BOARD_TITLE)
        .on_conflict_do_nothing(index_elements=["owner_id"])
    )
    return (
        await session.execute(select(OpeningBoard).where(OpeningBoard.owner_id == owner.id))
    ).scalar_one()


def _visible(settings: Settings, enabled: list[str]) -> ColumnElement[bool]:
    """Open (on the site and before its closing date), and either recent and from a
    company still enabled in the company list, or added by hand (those stay until their
    closing date or until closed)."""
    now = datetime.now(UTC)
    since = now - timedelta(days=settings.openings_max_age_days)
    return and_(
        Opening.closed_at.is_(None),
        or_(Opening.closes_at.is_(None), Opening.closes_at >= now),
        or_(
            Opening.source == MANUAL,
            and_(Opening.posted_at >= since, Opening.company_key.in_(enabled)),
        ),
    )


def _conditions(f: Filters, *, skip: str | None = None) -> list[ColumnElement[bool]]:
    out: list[ColumnElement[bool]] = []
    for word in f.q.split()[:8]:
        like = f"%{word.replace('%', '').replace('_', '')}%"
        out.append(
            or_(
                Opening.title.ilike(like),
                Opening.company.ilike(like),
                Opening.location.ilike(like),
                Opening.department.ilike(like),
            )
        )
    if f.track and skip != "track":
        out.append(literal(f.track) == any_(Opening.tracks))
    if f.family and skip != "family":
        out.append(Opening.role_family == f.family)
    if f.sector and skip != "sector":
        out.append(Opening.sector == f.sector)
    if f.company and skip != "company":
        out.append(Opening.company_key == f.company)
    if f.city and skip != "city":
        out.append(literal(f.city) == any_(Opening.cities))
    if f.seniority and skip != "seniority":
        out.append(Opening.seniority == f.seniority)
    if f.mba and skip != "mba":
        out.append(Opening.mentions_mba.is_(True))
    return out


async def _published_ids(session: AsyncSession, board: OpeningBoard) -> set[UUID]:
    rows = await session.execute(
        select(OpeningShare.opening_id).where(OpeningShare.board_id == board.id)
    )
    return set(rows.scalars())


async def _jobs_by_opening(session: AsyncSession, owner: User, ids: list[UUID]) -> dict[UUID, UUID]:
    if not ids:
        return {}
    rows = await session.execute(
        select(Job.opening_id, Job.id).where(Job.owner_id == owner.id, Job.opening_id.in_(ids))
    )
    return {opening_id: job_id for opening_id, job_id in rows.all() if opening_id}


def closed_reason(o: Opening, now: datetime | None = None) -> str | None:
    """Why it no longer takes applications, or None while open. A passed closing date
    closes it without a write, so this is the one place "closed" is decided."""
    if o.closed_at is not None:
        return o.closed_reason or "gone_from_site"
    if o.closes_at is not None and o.closes_at < (now or datetime.now(UTC)):
        return "past_closing_date"
    return None


def _is_closed(o: Opening) -> bool:
    return closed_reason(o) is not None


def _item(
    o: Opening, roles: RolesFile, published: set[UUID], jobs: dict[UUID, UUID]
) -> dict[str, Any]:
    return {
        "id": o.id,
        "title": o.title,
        "company": o.company,
        "company_key": o.company_key,
        "sector": o.sector,
        "location": o.location,
        "cities": list(o.cities or []),
        "posted_at": o.posted_at,
        "url": o.url,
        "role_family": o.role_family,
        "role_family_label": roles.family_by_key(o.role_family).label,
        "tracks": list(o.tracks or []),
        "seniority": o.seniority,
        "seniority_label": roles.level_by_key(o.seniority).label,
        "mentions_mba": o.mentions_mba,
        "published": o.id in published,
        "manual": o.source == MANUAL,
        "closes_at": o.closes_at,
        "closed": _is_closed(o),
        "closed_reason": closed_reason(o),
        "job_id": jobs.get(o.id),
    }


async def _facets(
    session: AsyncSession,
    base: list[ColumnElement[bool]],
    f: Filters,
    cfg: OpeningsConfig,
    names: dict[str, str],
) -> OpeningFacets:
    roles = cfg.roles

    async def counts(column: Any, skip: str) -> dict[str, int]:
        rows = await session.execute(
            select(column, func.count()).where(*base, *_conditions(f, skip=skip)).group_by(column)
        )
        return {str(k): int(n) for k, n in rows.all() if k is not None}

    tracks = await counts(func.unnest(Opening.tracks), "track")
    families = await counts(Opening.role_family, "family")
    sectors = await counts(Opening.sector, "sector")
    companies = await counts(Opening.company_key, "company")
    cities = await counts(func.unnest(Opening.cities), "city")
    levels = await counts(Opening.seniority, "seniority")
    mba = (
        await session.execute(
            select(func.count()).where(
                *base, *_conditions(f, skip="mba"), Opening.mentions_mba.is_(True)
            )
        )
    ).scalar_one()
    family_order = [*roles.family, roles.other]
    return OpeningFacets(
        tracks=[
            FacetOption(key=k, label=v, count=tracks.get(k, 0)) for k, v in roles.tracks.items()
        ],
        families=[
            FacetOption(key=fam.key, label=fam.label, count=families[fam.key])
            for fam in family_order
            if families.get(fam.key)
        ],
        sectors=[FacetOption(key=k, label=k, count=n) for k, n in sorted(sectors.items())],
        companies=sorted(
            (FacetOption(key=k, label=names.get(k, k), count=n) for k, n in companies.items()),
            key=lambda o: o.label.lower(),
        ),
        # Most openings first: the cities people look for are the big ones.
        cities=[
            FacetOption(key=k, label=k, count=n)
            for k, n in sorted(cities.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        seniorities=[
            FacetOption(key=s.key, label=s.label, count=levels[s.key])
            for s in roles.seniority
            if levels.get(s.key)
        ],
        mba=int(mba),
    )


async def list_openings(
    session: AsyncSession, settings: Settings, owner: User, f: Filters
) -> OpeningList:
    cfg = load_config(settings)
    companies = await companies_repo.companies(session, settings)
    enabled = [c.key for c in companies if c.enabled]
    board = await get_or_create_board(session, owner)
    published = await _published_ids(session, board)
    # The published view is the board as candidates see it: every published opening, any age.
    base: list[ColumnElement[bool]] = (
        [Opening.id.in_(published)] if f.published else [_visible(settings, enabled)]
    )
    where = [*base, *_conditions(f)]
    total = (await session.execute(select(func.count()).where(*where))).scalar_one()
    rows = (
        (
            await session.execute(
                select(Opening)
                .where(*where)
                .order_by(Opening.posted_at.desc(), Opening.title)
                .limit(max(1, min(f.limit, PAGE_MAX)))
                .offset(max(0, f.offset))
            )
        )
        .scalars()
        .all()
    )
    jobs = await _jobs_by_opening(session, owner, [o.id for o in rows])
    names = {c.key: c.name for c in companies}
    names.update(
        (
            await session.execute(
                select(Opening.company_key, Opening.company)
                .where(Opening.source == MANUAL)
                .distinct()
            )
        ).all()
    )
    facets = await _facets(session, base, f, cfg, names)
    status = await sync_status(session, settings, results=False)
    await session.commit()  # the board may have just been created
    return OpeningList(
        items=[OpeningItem(**_item(o, cfg.roles, published, jobs)) for o in rows],
        total=int(total),
        facets=facets,
        max_age_days=settings.openings_max_age_days,
        companies_enabled=len(enabled),
        sync=status,
        board=BoardInfo(token=board.token, title=board.title, count=len(published)),
    )


# ====================================================================== one opening


async def _get(session: AsyncSession, opening_id: UUID) -> Opening:
    opening = await session.get(Opening, opening_id)
    if opening is None:
        raise NotFoundError("Opening not found")
    return opening


async def ensure_description(
    session: AsyncSession,
    settings: Settings,
    opening: Opening,
    http_factory: Callable[[Settings], httpx.AsyncClient] | None = None,
) -> str | None:
    """Read the opening's own page once if the sync hasn't (description, closing date,
    exact posted date), store it and re-check the MBA mention. Returns an error code or
    None. The transaction is closed before the careers site is called."""
    if opening.raw_detail is not None or not opening.detail_ref:
        return None
    cfg = load_config(settings)
    row = await companies_repo.get_row(session, opening.company_key)
    company = companies_repo.to_company(row) if row else None
    if company is None:
        return "unknown_company"
    opening_id, ref = opening.id, opening.detail_ref
    await session.commit()
    started = time.perf_counter()
    try:
        with calls_for("opening_detail", extra={"opening_id": opening_id}):
            async with (http_factory or make_http)(settings) as client:
                detail = await sources.fetch_detail(
                    company, sources.PoliteClient(client, gap=0, retries=1), ref
                )
    except sources.SourceError as error:
        log.warning("opening_detail_failed", opening_id=str(opening_id), code=error.code)
        return error.code
    if detail is None:
        return None
    opening = await _get(session, opening_id)
    # The same fields the sync takes from the page (sources.apply_detail), then derive.
    opening.raw_detail = detail.raw
    opening.posted_at = detail.posted_at or opening.posted_at
    opening.closes_at = detail.closes_at or opening.closes_at
    opening.employment_type = detail.employment_type or opening.employment_type
    if detail.description:
        opening.description = detail.description
        opening.description_fetched_at = datetime.now(UTC)
        opening.description_fetch_ms = elapsed_ms(started)
    if detail.location:
        opening.location_raw = " ".join(detail.location.split())[:500]
    if detail.url:
        opening.url = detail.url
    derive(opening, cfg.roles, cfg.companies.region)
    await session.commit()
    return None


async def opening_detail(
    session: AsyncSession, settings: Settings, owner: User, opening_id: UUID
) -> OpeningDetail:
    opening = await _get(session, opening_id)
    error = await ensure_description(session, settings, opening)
    opening = await _get(session, opening_id)
    cfg = load_config(settings)
    board = await get_or_create_board(session, owner)
    published = await _published_ids(session, board)
    jobs = await _jobs_by_opening(session, owner, [opening.id])
    detail = OpeningDetail(
        **_item(opening, cfg.roles, published, jobs),
        department=opening.department,
        employment_type=opening.employment_type,
        description=opening.description,
        description_error=error,
        added_by=await _added_by(session, opening),
        can_edit=_can_edit(owner, opening),
    )
    await session.commit()
    return detail


async def set_published(
    session: AsyncSession, owner: User, opening_id: UUID, *, published: bool
) -> None:
    opening = await _get(session, opening_id)
    if published and _is_closed(opening):
        raise OpeningClosedError("This opening no longer takes applications")
    board = await get_or_create_board(session, owner)
    if published:
        await session.execute(
            insert(OpeningShare)
            .values(board_id=board.id, opening_id=opening_id, shared_by=owner.id)
            .on_conflict_do_nothing(constraint="uq_opening_shares_board_id_opening_id")
        )
    else:
        await session.execute(
            delete(OpeningShare).where(
                OpeningShare.board_id == board.id, OpeningShare.opening_id == opening_id
            )
        )
    await session.commit()


# ====================================================================== added by hand

MANUAL = "manual"


def _can_edit(user: User, opening: Opening) -> bool:
    return opening.source == MANUAL and (user.role == "admin" or opening.created_by == user.id)


async def _added_by(session: AsyncSession, opening: Opening) -> str | None:
    if opening.source != MANUAL or opening.created_by is None:
        return None
    user = await session.get(User, opening.created_by)
    return (user.name or user.email) if user else None


def _apply_manual(opening: Opening, body: OpeningInput, cfg: OpeningsConfig) -> None:
    """Put what the team typed on the opening, then derive its shown fields."""
    url = http_url(body.url.strip())
    if not url:
        raise ValidationFailedError("The apply link must start with https:// or http://")
    if body.closes_on < datetime.now(UTC).date():
        raise ValidationFailedError("The last day to apply is in the past")
    company = " ".join(body.company.split())
    opening.title = " ".join(body.title.split())
    opening.company = company
    opening.company_key = f"{MANUAL}:{slug(company)}"[:64]
    opening.sector = " ".join(body.sector.split())
    opening.location_raw = " ".join(body.location.split())
    opening.url = url
    opening.employment_type = body.employment_type
    opening.department = " ".join((body.department or "").split()) or None
    opening.closes_at = parse_closing(body.closes_on.isoformat())
    opening.description = body.description.strip()
    opening.description_fetched_at = datetime.now(UTC)
    derive(opening, cfg.roles, cfg.companies.region)


async def create_manual(
    session: AsyncSession, settings: Settings, user: User, body: OpeningCreate
) -> OpeningDetail:
    """An opening the team heard of directly. Shared like every opening; published on
    your candidate page too unless `publish` is false."""
    now = datetime.now(UTC)
    opening = Opening(
        source=MANUAL,
        external_id=uuid4().hex,
        posted_at=now,
        first_seen_at=now,
        last_seen_at=now,
        created_by=user.id,
    )
    _apply_manual(opening, body, load_config(settings))
    session.add(opening)
    await session.flush()
    opening_id = opening.id
    if body.publish:
        await set_published(session, user, opening_id, published=True)
    await session.commit()
    log.info("opening_added", opening_id=str(opening_id), user_id=str(user.id))
    return await opening_detail(session, settings, user, opening_id)


async def _editable(session: AsyncSession, user: User, opening_id: UUID) -> Opening:
    opening = await _get(session, opening_id)
    if opening.source != MANUAL:
        raise ForbiddenError("Openings from a careers site change there, not here")
    if not _can_edit(user, opening):
        raise ForbiddenError("Only the person who added it, or an admin, can change it")
    return opening


async def update_manual(
    session: AsyncSession, settings: Settings, user: User, opening_id: UUID, body: OpeningInput
) -> OpeningDetail:
    """Change what it says. Open or closed stays as it was: reopening is its own step."""
    opening = await _editable(session, user, opening_id)
    _apply_manual(opening, body, load_config(settings))
    await session.commit()
    log.info("opening_edited", opening_id=str(opening_id), user_id=str(user.id))
    return await opening_detail(session, settings, user, opening_id)


async def close_manual(
    session: AsyncSession, settings: Settings, user: User, opening_id: UUID
) -> OpeningDetail:
    """No longer taking applications: off the list, shown as closed to candidates.
    Closing a closed one changes nothing."""
    opening = await _editable(session, user, opening_id)
    if opening.closed_at is None:
        opening.closed_at = datetime.now(UTC)
        opening.closed_reason = "closed_by_team"
        await session.commit()
        log.info("opening_closed", opening_id=str(opening_id), user_id=str(user.id))
    return await opening_detail(session, settings, user, opening_id)


async def reopen_manual(
    session: AsyncSession, settings: Settings, user: User, opening_id: UUID
) -> OpeningDetail:
    """Take applications again. Its last day to apply must still be ahead (edit it first)."""
    opening = await _editable(session, user, opening_id)
    if opening.closes_at is not None and opening.closes_at < datetime.now(UTC):
        raise ValidationFailedError("Its last day to apply has passed: set a later one first")
    if opening.closed_at is not None:
        opening.closed_at = None
        opening.closed_reason = None
        await session.commit()
        log.info("opening_reopened", opening_id=str(opening_id), user_id=str(user.id))
    return await opening_detail(session, settings, user, opening_id)


async def rename_board(session: AsyncSession, owner: User, title: str) -> BoardInfo:
    board = await get_or_create_board(session, owner)
    board.title = " ".join(title.split())[:120]
    count = len(await _published_ids(session, board))
    await session.commit()
    return BoardInfo(token=board.token, title=board.title, count=count)


def jd_text(opening: Opening) -> str:
    """The opening as a job description for the scorer (title first: it becomes the
    provisional job title)."""
    head = f"{opening.title}\n{opening.company}" + (
        f" · {opening.location}" if opening.location else ""
    )
    return f"{head}\n\n{opening.description or ''}\n\nSource: {opening.url}".strip()


async def create_job(
    session: AsyncSession, storage: Storage, settings: Settings, owner: User, opening_id: UUID
) -> Job:
    """A job in the owner's workspace from this opening (the JD is parsed in the
    background like any pasted JD). The same opening twice returns the same job."""
    opening = await _get(session, opening_id)
    existing = (await _jobs_by_opening(session, owner, [opening.id])).get(opening.id)
    if existing is not None:
        return await job_service.get_owned_job(session, owner, existing)
    await ensure_description(session, settings, opening)
    opening = await _get(session, opening_id)
    if not opening.description:
        raise ValidationFailedError(
            "The careers site didn't return this opening's description; try again later"
        )
    company, opening_pk = opening.company, opening.id
    job = await job_service.create_job(session, storage, settings, owner, jd_text(opening))
    job = await job_service.get_owned_job(session, owner, job.id)
    job.opening_id = opening_pk
    if not job.company:
        job.company = company
    await session.commit()
    return job


# ====================================================================== public board


async def _board_by_token(session: AsyncSession, token: str) -> OpeningBoard:
    board = (
        await session.execute(select(OpeningBoard).where(OpeningBoard.token == token))
    ).scalar_one_or_none()
    if board is None:
        raise NotFoundError("This link doesn't work any more")
    return board


def _board_item(o: Opening, roles: RolesFile) -> dict[str, Any]:
    return {
        "id": o.id,
        "title": o.title,
        "company": o.company,
        "sector": o.sector,
        "location": o.location,
        "cities": list(o.cities or []),
        "posted_at": o.posted_at,
        "url": o.url,
        "role_family_label": roles.family_by_key(o.role_family).label,
        "seniority_label": roles.level_by_key(o.seniority).label,
        "mentions_mba": o.mentions_mba,
        "closes_at": o.closes_at,
        "closed": _is_closed(o),
        "closed_reason": closed_reason(o),
    }


async def board_view(session: AsyncSession, settings: Settings, token: str) -> BoardView:
    board = await _board_by_token(session, token)
    roles = load_config(settings).roles
    rows = (
        await session.execute(
            select(Opening)
            .join(OpeningShare, OpeningShare.opening_id == Opening.id)
            .where(OpeningShare.board_id == board.id)
            .order_by(
                or_(Opening.closed_at.is_not(None), Opening.closes_at < datetime.now(UTC)),
                Opening.posted_at.desc(),
            )
        )
    ).scalars()
    return BoardView(
        title=board.title, openings=[BoardOpening(**_board_item(o, roles)) for o in rows]
    )


async def board_opening(
    session: AsyncSession, settings: Settings, token: str, opening_id: UUID
) -> BoardOpeningDetail:
    board = await _board_by_token(session, token)
    if opening_id not in await _published_ids(session, board):
        raise NotFoundError("Opening not found")
    opening = await _get(session, opening_id)
    await ensure_description(session, settings, opening)
    opening = await _get(session, opening_id)
    roles = load_config(settings).roles
    return BoardOpeningDetail(**_board_item(opening, roles), description=opening.description)


# ====================================================================== maintenance


DERIVED = ("location", "cities", "employment_type", "role_family", "tracks", "seniority")


async def rederive(session: AsyncSession, settings: Settings) -> dict[str, int]:
    """Apply the current companies.toml cities and roles.toml to every stored opening
    (derive), from what is stored: no site is read. Returns how many changed, per field."""
    cfg = openings_config.load(settings.openings_companies_file, settings.openings_roles_file)
    changed = dict.fromkeys(("openings", *DERIVED, "mentions_mba"), 0)
    for o in (await session.execute(select(Opening))).scalars():
        before = {k: getattr(o, k) for k in (*DERIVED, "mentions_mba")}
        derive(o, cfg.roles, cfg.companies.region)
        diff = [k for k, v in before.items() if getattr(o, k) != v]
        for k in diff:
            changed[k] += 1
        changed["openings"] += bool(diff)
    await session.commit()
    return changed


async def describe(session: AsyncSession, key: str) -> dict[str, Any] | None:
    """Everything stored about one opening (by id or careers-page URL), for debugging:
    what the site said (raw, raw_detail), what was derived from it, and its state."""
    stmt = select(Opening)
    try:
        stmt = stmt.where(Opening.id == UUID(key))
    except ValueError:
        stmt = stmt.where(Opening.url == key)
    o = (await session.execute(stmt.limit(1))).scalar_one_or_none()
    if o is None:
        return None
    columns = {c.key: getattr(o, c.key) for c in Opening.__table__.columns}
    for big in ("description", "raw", "raw_detail"):
        value = columns.pop(big)
        columns[f"{big}_chars"] = len(json.dumps(value, default=str)) if value else 0
    return {
        "opening": columns,
        "closed": _is_closed(o),
        "raw_keys": sorted((o.raw or {}).keys()),
        "raw_detail_keys": sorted((o.raw_detail or {}).keys()),
        "raw": o.raw,
        "raw_detail": o.raw_detail,
    }
