"""Global search (JSearch) end to end: a sync reads the feed through the credit ledger
and cache, stores each job under its real employer, never closes them, and the list can
tell them from careers-site openings. Also: the monthly limit, no key, paging, the date
window narrowing, the schedule, and editing the queries. Real Postgres; JSearch and the
careers site are a MockTransport whose answers come from a real search-v2 answer."""

import copy
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import func, select, text

from app.core.config import Settings
from app.core.http_trace import traced_client
from app.db.models import JSearchCall, Opening, OpeningFetch
from app.main import create_app
from app.services import auth_service, openings_service
from tests.conftest import DbContext

NOW = datetime.now(UTC)
KEY = "test-key-do-not-record"
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "jsearch" / "search_fresher_india.json"

COMPANIES = """
[region]
name = "India"
iso2 = "IN"
iso3 = "IND"

[[region.city]]
name = "New Delhi"
state = "Delhi"
aliases = ["Delhi"]

[[company]]
key = "spg"
name = "S&P Global"
sector = "Banking & Financial Services"
source = "greenhouse"
board = "spg"

[[company]]
key = "global-search"
name = "Global search"
sector = "Global search"
source = "jsearch"
queries = ["fresher jobs in India"]
pages_per_query = 1
every_hours = 24
"""


def _page(n: int, *, full: bool = True) -> dict[str, Any]:
    """The real answer, dated within the last days, ids made unique per page. A page that
    isn't full has 4 jobs and no cursor."""
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    jobs = data["data"]["jobs"] if full else data["data"]["jobs"][:4]
    for i, job in enumerate(jobs):
        job["job_uid"] = f"p{n}-{i}"
        job["job_posted_at_datetime_utc"] = (NOW - timedelta(days=1 + i % 3)).isoformat()
    data["data"]["jobs"] = jobs
    data["data"]["cursor"] = f"cursor-after-{n}" if full else None
    return data


class FakeJSearch:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.pages = {1: _page(1), 2: _page(2, full=False)}
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "boards-api.greenhouse.io":
            return httpx.Response(200, json={"jobs": []})
        assert request.url.host == "api.openwebninja.com"
        assert request.url.path == "/jsearch/search-v2"
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "nope"})
        page = 2 if request.url.params.get("cursor") else 1
        return httpx.Response(
            200,
            json=copy.deepcopy(self.pages[page]),
            headers={"x-rapidapi-billing": "Queries=1; Requests=1"},
        )


@pytest.fixture
def api(db: DbContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeJSearch:
    path = tmp_path / "companies.toml"
    path.write_text(COMPANIES)
    db.settings.openings_companies_file = path
    db.settings.openings_request_gap_seconds = 0
    db.settings.jsearch_api_key = SecretStr(KEY)
    fake = FakeJSearch()

    def make_http(_: Settings) -> httpx.AsyncClient:
        return traced_client(transport=httpx.MockTransport(fake))

    monkeypatch.setattr(openings_service, "make_http", make_http)
    return fake


@asynccontextmanager
async def admin(db: DbContext) -> AsyncIterator[AsyncClient]:
    async with db.sessionmaker() as session:
        await auth_service.upsert_user(
            session, email="admin@example.com", name="Ad", password="pw-123", role="admin"
        )
    app = create_app(db.settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        res = await http.post(
            "/api/v1/auth/login", json={"email": "admin@example.com", "password": "pw-123"}
        )
        assert res.status_code == 200, res.text
        yield http


def ok(res: httpx.Response, status: int = 200) -> Any:
    assert res.status_code == status, res.text
    return res.json() if res.content else None


GS = "/api/v1/openings/global-search"


async def check_feed(http: AsyncClient) -> dict[str, Any]:
    """Search now on the Global search page, then the page (newest run first)."""
    ok(await http.post(f"{GS}/check"), 202)
    await openings_service.wait_for_background()
    detail = ok(await http.get(GS))
    return detail  # type: ignore[no-any-return]


async def ledger(db: DbContext) -> list[JSearchCall]:
    async with db.sessionmaker() as session:
        rows = await session.execute(select(JSearchCall).order_by(JSearchCall.created_at))
        return list(rows.scalars())


async def test_a_sync_stores_job_board_jobs_under_their_employers(
    db: DbContext, api: FakeJSearch
) -> None:
    async with admin(db) as http:
        ok(await http.post("/api/v1/openings/sync"), 202)
        await openings_service.wait_for_background()
        status = ok(await http.get("/api/v1/openings/sync"))
        feed = next(r for r in status["results"] if r["company_key"] == "global-search")
        # S&P Global's job is left out: its careers site is read already.
        assert (feed["status"], feed["found"], feed["requests"]) == ("ok", 9, 1)
        assert feed["complete"] is False  # a search never sees every job: nothing closes

        listed = ok(await http.get("/api/v1/openings", params={"origin": "global"}))
        assert listed["total"] == 9
        item = next(i for i in listed["items"] if i["company"] == "PlanetSpark")
        assert item["origin"] == "global" and item["publisher"] == "LinkedIn"
        assert item["company_key"] == "jsearch:planetspark"
        assert item["sector"] == "Global search" and "New Delhi" in item["cities"]
        companies = {f["label"] for f in listed["facets"]["companies"]}
        assert "PlanetSpark" in companies and "Global search" not in companies
        assert listed["facets"]["origins"] == [
            {"key": "companies", "label": "Company openings", "count": 0},
            {"key": "global", "label": "Global search", "count": 9},
        ]
        assert ok(await http.get("/api/v1/openings", params={"origin": "companies"}))["total"] == 0
        # The two are apart: the feed is not a company, nor counted as one.
        assert listed["companies_enabled"] == 1
        companies_page = ok(await http.get("/api/v1/openings/companies"))
        assert [c["key"] for c in companies_page["companies"]] == ["spg"]
        assert "jsearch" not in companies_page["sources"]
        missing = await http.get("/api/v1/openings/companies/global-search")
        assert missing.status_code == 404

        detail = ok(await http.get(f"/api/v1/openings/{item['id']}"))
        assert detail["description"] and len(detail["description"]) > 1000

    calls = await ledger(db)
    assert [(c.status, c.credits, c.jobs, c.page, c.trigger) for c in calls] == [
        ("ok", 1, 10, 1, "sync")
    ]
    assert calls[0].params["date_posted"] == "week" and "x-api-key" not in calls[0].params
    # The key travels only in the header: in no recorded call and not in the URL.
    request = api.requests[0]
    assert request.headers["x-api-key"] == KEY and KEY not in str(request.url)
    async with db.sessionmaker() as session:
        dumped = await session.execute(text("SELECT CAST(a.* AS text) FROM api_calls a"))
        recorded = [r for (r,) in dumped.all()]
        ledger_text = await session.execute(text("SELECT CAST(j.* AS text) FROM jsearch_calls j"))
        recorded += [r for (r,) in ledger_text.all()]
    assert recorded and not any(KEY in r for r in recorded)


async def test_asking_again_soon_is_served_from_the_cache_and_full_syncs_skip_the_feed(
    db: DbContext, api: FakeJSearch
) -> None:
    async with admin(db) as http:
        first = await check_feed(http)
        assert first["history"][0]["credits"] == 1
        again = await check_feed(http)  # "Check now" ignores the schedule, not the cache
        assert len(api.requests) == 1
        assert again["history"][0]["status"] == "ok"
        assert again["history"][0]["credits"] == 0 and again["history"][0]["cached_pages"] == 1
        assert again["credits"]["used"] == 1 and again["credits"]["limit"] == 200

        # A full sync reads the feed only when it's due (every 24 hours).
        ok(await http.post("/api/v1/openings/sync"), 202)
        await openings_service.wait_for_background()
        status = ok(await http.get("/api/v1/openings/sync"))
        assert "global-search" not in {r["company_key"] for r in status["results"]}
    assert len(api.requests) == 1


async def test_the_monthly_limit_is_never_passed(db: DbContext, api: FakeJSearch) -> None:
    db.settings.jsearch_monthly_credits = 1
    db.settings.jsearch_cache_hours = 0
    async with admin(db) as http:
        assert (await check_feed(http))["history"][0]["status"] == "ok"
        skipped = await check_feed(http)
        last = skipped["history"][0]
        assert (last["status"], last["error_code"], last["requests"]) == (
            "skipped",
            "over_budget",
            0,
        )
        assert skipped["credits"] == {**skipped["credits"], "used": 1, "left": 0}
        # Still listed: what was stored stays until it's older than the window.
        listed = ok(await http.get("/api/v1/openings", params={"origin": "global"}))
        assert listed["total"] == 9
    assert len(api.requests) == 1


async def test_no_key_no_call(db: DbContext, api: FakeJSearch) -> None:
    db.settings.jsearch_api_key = None
    async with admin(db) as http:
        last = (await check_feed(http))["history"][0]
        assert (last["status"], last["error_code"]) == ("skipped", "no_api_key")
        assert (await check_feed(http))["credits"]["key_set"] is False
    assert api.requests == [] and await ledger(db) == []


async def test_a_refused_key_fails_the_read_and_costs_nothing(
    db: DbContext, api: FakeJSearch
) -> None:
    api.status = 401
    async with admin(db) as http:
        detail = await check_feed(http)
    last = detail["history"][0]
    assert (last["status"], last["error_code"]) == ("failed", "http_401")
    calls = await ledger(db)
    assert [(c.status, c.credits) for c in calls] == [("http_401", 0)]
    # Why, for debugging (make global-search): the API's own words, never served as cache.
    assert calls[0].response == {"error": '{"message":"nope"}'}


async def test_paging_stops_at_a_short_page_and_a_recent_query_asks_for_3_days(
    db: DbContext, api: FakeJSearch
) -> None:
    db.settings.jsearch_cache_hours = 0
    async with admin(db) as http:
        fields = ok(await http.get(GS))["fields"]
        ok(await http.put(GS, json={**fields, "pages_per_query": 3}))
        await check_feed(http)
        # Page 1 is full (cursor), page 2 has 4 jobs: no page 3.
        assert [r.url.params.get("cursor") for r in api.requests] == [None, "cursor-after-1"]
        await check_feed(http)
    assert [r.url.params["date_posted"] for r in api.requests] == ["week", "week", "3days", "3days"]
    assert sum(c.credits for c in await ledger(db)) == 4


async def test_the_schedule_starts_the_feed_when_due(db: DbContext, api: FakeJSearch) -> None:
    db.settings.openings_schedule_enabled = True
    db.settings.openings_auto_sync_hours = 0  # careers sites: off; the feed has its own
    async with db.sessionmaker() as session:
        sync = await openings_service.start_due(session, db.settings)
    assert sync is not None and sync.company_key == "global-search" and sync.trigger == "auto"
    await openings_service.OpeningsSyncer(db.settings, db.sessionmaker).run(sync.id)
    async with db.sessionmaker() as session:
        assert await openings_service.start_due(session, db.settings) is None  # not due
        # 25 hours later it's due again.
        await session.execute(
            text("UPDATE opening_fetches SET created_at = now() - interval '25 hours'")
        )
        await session.commit()
        again = await openings_service.start_due(session, db.settings)
        assert again is not None and again.company_key == "global-search"
        reads = await session.execute(select(func.count()).select_from(OpeningFetch))
        assert reads.scalar_one() == 1
    # Off: nothing starts.
    db.settings.openings_schedule_enabled = False
    async with db.sessionmaker() as session:
        await session.execute(text("UPDATE opening_syncs SET status = 'done'"))
        await session.commit()
        assert await openings_service.start_due(session, db.settings) is None
    assert len(api.requests) == 1


async def test_the_schedule_runs_careers_sites_every_n_hours(
    db: DbContext, api: FakeJSearch
) -> None:
    db.settings.openings_schedule_enabled = True
    db.settings.openings_auto_sync_hours = 12
    async with db.sessionmaker() as session:
        first = await openings_service.start_due(session, db.settings)
        assert first is not None and first.company_key is None and first.trigger == "auto"
        # One runs already: nothing else starts.
        assert await openings_service.start_due(session, db.settings) is None


async def test_admins_edit_the_queries_and_test_them(db: DbContext, api: FakeJSearch) -> None:
    async with admin(db) as http:
        detail = ok(await http.get(GS))
        assert detail["fields"] == {
            "enabled": True,
            "queries": ["fresher jobs in India"],
            "pages_per_query": 1,
            "every_hours": 24,
        }
        assert detail["credits"]["planned"] == 1 and detail["credits"]["next_run_at"]
        changed = ok(
            await http.put(
                GS,
                json={
                    **detail["fields"],
                    "queries": ["  MBA fresher  marketing ", "graduate engineer trainee", " "],
                },
            )
        )
        fields = changed["fields"]
        assert fields["queries"] == ["MBA fresher marketing", "graduate engineer trainee"]
        assert changed["credits"]["planned"] == 2 and changed["updated_by"] == "Ad"
        for bad in ({"queries": [" "]}, {"every_hours": 1}):
            assert (await http.put(GS, json={**fields, **bad})).status_code == 422
        # Global search can't be added as a company.
        as_company = {"name": "X", "sector": "Y", "source": "jsearch"}
        assert (await http.post("/api/v1/openings/companies", json=as_company)).status_code == 422

        tested = ok(await http.post(f"{GS}/test", json=fields))
        assert tested["ok"] and tested["found"] == 10 and tested["requests"] == 1
        assert " · " in tested["sample"][0]["title"]  # title · employer
        # Testing again soon: from the cache, free.
        assert ok(await http.post(f"{GS}/test", json=fields))["requests"] == 0
    assert len(api.requests) == 1
    params = api.requests[0].url.params
    assert params["query"] == "MBA fresher marketing"
    assert "job_requirements" not in params  # no filters: they emptied pages (ADR-0017)
    assert [c.trigger for c in await ledger(db)] == ["test"]


async def test_undated_jobs_are_dated_when_found_and_one_job_on_two_boards_is_kept_once(
    db: DbContext, api: FakeJSearch
) -> None:
    """Since 2026-12-04 the API sends no dates for India, and boards repost one job under
    new job_uids (real: "Management Trainee - MBA Fresher HR BFSI" 4 times on a page)."""
    page = _page(1, full=False)  # 4 jobs, no next page
    for job in page["data"]["jobs"]:
        job["job_posted_at_datetime_utc"] = None
        job["job_posted_at_timestamp"] = None
    repost = copy.deepcopy(page["data"]["jobs"][0])
    repost["job_uid"], repost["job_publisher"] = "repost-1", "Jobaaj"
    page["data"]["jobs"].append(repost)
    api.pages = {1: page}
    async with admin(db) as http:
        await check_feed(http)
    async with db.sessionmaker() as session:
        rows = (
            (await session.execute(select(Opening).where(Opening.feed_key == "global-search")))
            .scalars()
            .all()
        )
        fetch = (
            await session.execute(
                select(OpeningFetch).order_by(OpeningFetch.created_at.desc()).limit(1)
            )
        ).scalar_one()
    assert len(rows) == 4 and "repost-1" not in {r.external_id for r in rows}
    found_at = {r.external_id: r.posted_at for r in rows}
    assert all(abs((t - datetime.now(UTC)).total_seconds()) < 120 for t in found_at.values())
    q = fetch.notes["queries"][0]
    assert (q["jobs"], q["undated"], q["duplicates"], q["left_out"]) == (5, 5, 1, 0)

    # Found again later, from another board this time: not stored twice, and not newer.
    later = copy.deepcopy(page)
    later["data"]["jobs"] = [copy.deepcopy(repost)]
    later["data"]["jobs"][0]["job_uid"] = "repost-2"
    api.pages = {1: later}
    db.settings.jsearch_cache_hours = 0
    async with admin(db) as http:
        await check_feed(http)
    async with db.sessionmaker() as session:
        again = (
            (await session.execute(select(Opening).where(Opening.feed_key == "global-search")))
            .scalars()
            .all()
        )
    assert {r.external_id: r.posted_at for r in again} == found_at
