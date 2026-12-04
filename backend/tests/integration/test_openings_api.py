"""Job openings end to end: sync from (fake) careers sites -> list and filter -> open one
(description fetched once) -> publish -> the public candidate page -> add as a job.
Real Postgres; the careers sites are a MockTransport."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.http_trace import traced_client
from app.main import create_app
from app.services import auth_service, openings_service
from app.storage import get_storage
from tests.conftest import DbContext

NOW = datetime.now(UTC)

COMPANIES = """
[region]
name = "India"
iso2 = "IN"
iso3 = "IND"

[[region.city]]
name = "Bengaluru"
state = "Karnataka"
aliases = ["Bangalore"]

[[region.city]]
name = "Mumbai"
state = "Maharashtra"

[[company]]
key = "acme"
name = "Acme Bank"
sector = "Banking & Financial Services"
source = "greenhouse"
board = "acme"

[[company]]
key = "globex"
name = "Globex"
sector = "FMCG & Consumer Goods"
source = "workday"
tenant = "globex"
pod = "wd5"
site = "Ext"

[[company]]
key = "down"
name = "Down Corp"
sector = "Technology"
source = "lever"
board = "down"
"""


BRAND_JD = (
    "<p>Own the brand plan for a 500-crore portfolio: consumer insight, media and trade"
    " spends, new launches and P&L. Work with sales, supply chain and agencies to grow"
    " share in modern trade and e-commerce. Lead the annual brand plan, track Nielsen"
    " data and present the quarterly review to the leadership team.</p>"
)


class FakeSites:
    """Acme (Greenhouse): a BA and an engineer in India, one old, one in London.
    Globex (Workday): a brand manager in India whose description is on its own page."""

    def __init__(self) -> None:
        self.acme_jobs: list[dict[str, Any]] = [
            self.gh(
                1,
                "Business Analyst",
                "Mumbai",
                1,
                "<p>MBA from a top school. Gather requirements from business teams, write"
                " user stories, model processes and work with engineering on delivery. SQL"
                " and Excel for analysis; clear writing for stakeholders.</p>",
            ),
            self.gh(
                2,
                "Software Engineer",
                "Bengaluru",
                2,
                "<p>Java services for payments: design APIs, write tests, review code and run"
                " what you build in production. Three years with Java and Spring, SQL"
                " databases and cloud deployment; on call one week in six.</p>",
            ),
            self.gh(3, "Credit Analyst", "Mumbai", 20, "<p>old</p>"),
            self.gh(4, "Business Analyst", "London", 1, "<p>UK</p>"),
        ]
        self.calls: dict[str, int] = {}
        # What Globex's own job page says: posted 3 days ago (its list only says
        # "Yesterday"), open for applications until the end of `globex_end`.
        self.globex_start = (NOW - timedelta(days=3)).date().isoformat()
        self.globex_end = (NOW + timedelta(days=6)).date().isoformat()

    @staticmethod
    def gh(n: int, title: str, place: str, age_days: int, content: str) -> dict[str, Any]:
        return {
            "id": n,
            "title": title,
            "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{n}",
            "location": {"name": place},
            "first_published": (NOW - timedelta(days=age_days)).isoformat(),
            "content": content,
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.calls[host] = self.calls.get(host, 0) + 1
        if host == "boards-api.greenhouse.io":
            return httpx.Response(200, json={"jobs": self.acme_jobs})
        if host == "globex.wd5.myworkdayjobs.com":
            if request.method == "GET":
                return httpx.Response(
                    200,
                    json={
                        "jobPostingInfo": {
                            "jobDescription": "<p>PGDM / MBA with 2 years in FMCG</p>" + BRAND_JD,
                            "location": "Mumbai, India",
                            "startDate": self.globex_start,
                            "endDate": self.globex_end,
                            "timeType": "Full time",
                            "jobReqId": "R9",
                        }
                    },
                )
            body = json.loads(request.content)
            if body["limit"] == 1:
                facets = [
                    {
                        "facetParameter": "locationCountry",
                        "values": [{"descriptor": "India", "id": "in"}],
                    }
                ]
                return httpx.Response(200, json={"total": 1, "facets": facets, "jobPostings": []})
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "jobPostings": [
                        {
                            "title": "Assistant Brand Manager",
                            "externalPath": "/job/Mumbai/Assistant-Brand-Manager_R9",
                            "locationsText": "Mumbai",
                            "postedOn": "Posted Yesterday",
                            "bulletFields": ["R9"],
                        }
                    ],
                },
            )
        return httpx.Response(503)  # Down Corp's site is down


@pytest.fixture
def sites(db: DbContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeSites:
    path = tmp_path / "companies.toml"
    path.write_text(COMPANIES)
    db.settings.openings_companies_file = path
    db.settings.openings_request_gap_seconds = 0
    fake = FakeSites()

    def make_http(_: Settings) -> httpx.AsyncClient:
        # Traced like the real client: every careers-site request lands in api_calls.
        return traced_client(transport=httpx.MockTransport(fake))

    monkeypatch.setattr(openings_service, "make_http", make_http)
    # Retries back off for seconds: no waiting in tests.
    monkeypatch.setattr("app.openings.sources.asyncio.sleep", _no_sleep)
    return fake


async def _no_sleep(_: float) -> None:
    return None


@asynccontextmanager
async def signed_in(
    db: DbContext, email: str = "alice@example.com", role: str | None = None
) -> AsyncIterator[AsyncClient]:
    async with db.sessionmaker() as session:
        await auth_service.upsert_user(
            session, email=email, name=email[:3], password="pw-123", role=role
        )
    app = create_app(db.settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        res = await http.post("/api/v1/auth/login", json={"email": email, "password": "pw-123"})
        assert res.status_code == 200, res.text
        yield http


def anonymous(db: DbContext) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=create_app(db.settings)), base_url="http://t")


def ok(res: httpx.Response, status: int = 200) -> Any:
    assert res.status_code == status, res.text
    return res.json() if res.content else None


async def sync(http: AsyncClient) -> dict[str, Any]:
    """Gather openings now (`http` must be an admin's: only admins start a gathering)."""
    started = ok(await http.post("/api/v1/openings/sync"), 202)
    assert started["status"] == "running"
    await openings_service.wait_for_background()
    return ok(await http.get("/api/v1/openings/sync"))  # type: ignore[no-any-return]


async def test_sync_list_filter_publish_and_the_candidate_page(
    db: DbContext, sites: FakeSites
) -> None:
    async with signed_in(db, role="admin") as http:
        empty = ok(await http.get("/api/v1/openings"))
        assert empty["items"] == [] and empty["sync"] is None
        assert empty["companies_enabled"] == 3

        status = await sync(http)
        assert status["status"] == "done"
        assert (status["companies"], status["companies_failed"], status["seen"]) == (3, 1, 3)
        by_key = {r["company_key"]: r for r in status["results"]}
        assert by_key["down"]["status"] == "failed"
        assert by_key["down"]["error_code"] == "http_503"
        assert by_key["acme"]["found"] == 2 and by_key["acme"]["complete"]
        assert by_key["globex"]["found"] == 1
        assert status["companies_done"] == 3  # the progress, complete
        assert all(r["duration_ms"] >= 0 for r in status["results"])
        # Every careers-site request is traced to the sync and who started it (ADR-0011).
        async with db.sessionmaker() as session:
            traced = (
                await session.execute(
                    text(
                        "SELECT a.trigger, u.email, a.origin, a.outcome, a.context "
                        "FROM api_calls a LEFT JOIN users u ON u.id = a.user_id"
                    )
                )
            ).all()
        assert len(traced) >= sum(r["requests"] for r in status["results"]) > 0
        assert {(t[0], t[1], t[2]) for t in traced} == {
            ("openings_sync", "alice@example.com", "openings:api")
        }
        assert any(t[3] == "http_503" for t in traced)
        assert all("opening_sync_id" in t[4] for t in traced)

        listing = ok(await http.get("/api/v1/openings"))
        titles = [i["title"] for i in listing["items"]]
        assert sorted(titles) == [
            "Assistant Brand Manager",
            "Business Analyst",
            "Software Engineer",
        ]
        assert listing["total"] == 3
        facets = listing["facets"]
        assert {f["key"]: f["count"] for f in facets["tracks"]} == {"mba": 2, "engineering": 1}
        assert facets["mba"] == 2  # BA (list text) + brand manager (description read in sync)
        assert {f["label"] for f in facets["companies"]} == {"Acme Bank", "Globex"}

        mba = ok(await http.get("/api/v1/openings", params={"track": "mba"}))
        assert {i["title"] for i in mba["items"]} == {"Business Analyst", "Assistant Brand Manager"}
        # The track filter doesn't narrow its own counts.
        assert {f["key"]: f["count"] for f in mba["facets"]["tracks"]} == {
            "mba": 2,
            "engineering": 1,
        }
        ba = ok(await http.get("/api/v1/openings", params={"family": "business_analyst"}))
        assert [i["title"] for i in ba["items"]] == ["Business Analyst"]
        assert ok(await http.get("/api/v1/openings", params={"q": "brand globex"}))["total"] == 1
        assert ok(await http.get("/api/v1/openings", params={"sector": "Technology"}))["total"] == 0
        # Cities: "Bengaluru" from the site; counts like every other filter.
        assert {f["key"]: f["count"] for f in facets["cities"]} == {"Mumbai": 2, "Bengaluru": 1}
        in_mumbai = ok(await http.get("/api/v1/openings", params={"city": "Mumbai"}))
        assert sorted(i["title"] for i in in_mumbai["items"]) == [
            "Assistant Brand Manager",
            "Business Analyst",
        ]

        brand = next(i for i in listing["items"] if i["company_key"] == "globex")
        assert brand["mentions_mba"] is True
        detail = ok(await http.get(f"/api/v1/openings/{brand['id']}"))
        assert detail["description"].startswith("PGDM / MBA with 2 years in FMCG\n\nOwn the brand")
        # The fuller one from its own page ("Mumbai, India"), in the one shown form.
        assert (detail["location"], detail["cities"]) == ("Mumbai", ["Mumbai"])
        assert detail["url"] == (
            "https://globex.wd5.myworkdayjobs.com/Ext/job/Mumbai/Assistant-Brand-Manager_R9"
        )

        # Publish two; the candidate page shows exactly those, with apply links.
        # Publishing adds each to Jobs too (its JD read, prep gathered: docs/adr/0015).
        jobs = [
            ok(await http.put(f"/api/v1/openings/{i['id']}/publish")) for i in listing["items"][:2]
        ]
        again = ok(await http.put(f"/api/v1/openings/{listing['items'][0]['id']}/publish"))
        assert again == jobs[0]  # twice: the same job
        listed = {j["id"] for j in ok(await http.get("/api/v1/jobs"))}
        assert {j["job_id"] for j in jobs} <= listed and len(set(map(str, jobs))) == 2
        published = ok(await http.get("/api/v1/openings", params={"published": "true"}))
        assert published["total"] == 2 and all(i["published"] for i in published["items"])
        board = published["board"]
        assert board["count"] == 2

        ok(await http.patch("/api/v1/openings/board", json={"title": "IIM Placements: open roles"}))
        async with anonymous(db) as public:
            view = ok(await public.get(f"/api/v1/board/{board['token']}"))
            assert view["title"] == "IIM Placements: open roles"
            assert {o["id"] for o in view["openings"]} == {i["id"] for i in published["items"]}
            assert all(o["url"].startswith("https://") for o in view["openings"])
            assert not {"owner_id", "email", "job_id", "published", "tracks"} & set(
                view["openings"][0]
            )
            one = view["openings"][0]
            got = ok(await public.get(f"/api/v1/board/{board['token']}/openings/{one['id']}"))
            assert got["description"]
            # Not published: not reachable through the board.
            other = next(
                i
                for i in listing["items"]
                if not i["published"] and i["id"] not in {o["id"] for o in view["openings"]}
            )
            res = await public.get(f"/api/v1/board/{board['token']}/openings/{other['id']}")
            assert res.status_code == 404
            assert (await public.get("/api/v1/board/not-a-token")).status_code == 404
            # The signed-in API is not public.
            assert (await public.get("/api/v1/openings")).status_code == 401

        await http.delete(f"/api/v1/openings/{one['id']}/publish")
        async with anonymous(db) as public:
            view = ok(await public.get(f"/api/v1/board/{board['token']}"))
            assert len(view["openings"]) == 1

    # Another account has its own (empty) page; openings are shared data.
    async with signed_in(db, "bob@example.com") as bob:
        theirs = ok(await bob.get("/api/v1/openings"))
        assert theirs["total"] == 3 and theirs["board"]["count"] == 0
        assert theirs["board"]["token"] != board["token"]


async def test_second_sync_updates_and_closes_what_a_complete_read_no_longer_shows(
    db: DbContext, sites: FakeSites
) -> None:
    async with signed_in(db, role="admin") as http:
        await sync(http)
        globex_calls = sites.calls["globex.wd5.myworkdayjobs.com"]
        sites.acme_jobs = [j for j in sites.acme_jobs if j["id"] != 2]  # the engineer is filled
        async with db.sessionmaker() as session:  # allow a refresh now
            await session.execute(
                text("UPDATE opening_syncs SET started_at = started_at - interval '1 hour'")
            )
            await session.commit()
        status = await sync(http)
        acme = next(r for r in status["results"] if r["company_key"] == "acme")
        assert (acme["found"], acme["added"], acme["closed"]) == (1, 0, 1)
        listing = ok(await http.get("/api/v1/openings"))
        assert "Software Engineer" not in {i["title"] for i in listing["items"]}
        # Globex's description was stored the first time: only its list was read again.
        assert sites.calls["globex.wd5.myworkdayjobs.com"] - globex_calls == 2


async def test_refresh_limits(db: DbContext, sites: FakeSites) -> None:
    async with signed_in(db) as recruiter:  # only admins start a gathering
        res = await recruiter.post("/api/v1/openings/sync")
        assert res.status_code == 403 and res.json()["error"]["code"] == "FORBIDDEN"
    async with signed_in(db, role="admin") as http:
        await sync(http)
        res = await http.post("/api/v1/openings/sync")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "OPENINGS_SYNC_TOO_SOON"

        async with db.sessionmaker() as session:
            await session.execute(
                text(
                    "INSERT INTO opening_syncs (id, status, trigger, max_age_days, started_at) "
                    "VALUES (gen_random_uuid(), 'running', 'api', 7, now())"
                )
            )
            await session.commit()
        res = await http.post("/api/v1/openings/sync")
        assert res.json()["error"]["code"] == "OPENINGS_SYNC_RUNNING"

        # A "running" sync from a process that died is given up on.
        async with db.sessionmaker() as session:
            await session.execute(
                text("UPDATE opening_syncs SET started_at = started_at - interval '2 hours'")
            )
            await session.commit()
        assert (await http.post("/api/v1/openings/sync")).status_code == 202
        await openings_service.wait_for_background()
        async with db.sessionmaker() as session:
            statuses = (
                (
                    await session.execute(
                        text("SELECT status FROM opening_syncs ORDER BY started_at")
                    )
                )
                .scalars()
                .all()
            )
        assert statuses == ["done", "failed", "done"]


async def test_opening_the_page_never_starts_a_sync(db: DbContext, sites: FakeSites) -> None:
    async with signed_in(db) as http:
        first = ok(await http.get("/api/v1/openings"))
        assert first["sync"] is None
        async with db.sessionmaker() as session:
            assert (
                await session.execute(text("SELECT count(*) FROM opening_syncs"))
            ).scalar_one() == 0


async def test_publishing_an_opening_makes_its_job(db: DbContext, sites: FakeSites) -> None:
    db.settings.openings_fetch_descriptions = False  # read when needed instead
    async with signed_in(db, role="admin") as http:
        await sync(http)
        listing = ok(await http.get("/api/v1/openings", params={"company": "globex"}))
        brand = listing["items"][0]
        assert brand["mentions_mba"] is None  # description not read yet

        made = ok(await http.put(f"/api/v1/openings/{brand['id']}/publish"))
        again = ok(await http.put(f"/api/v1/openings/{brand['id']}/publish"))
        assert made["job_id"] == again["job_id"]
        # Publish is the only way an opening becomes a job.
        assert (await http.post(f"/api/v1/openings/{brand['id']}/job")).status_code in (404, 405)

        job = ok(await http.get(f"/api/v1/jobs/{made['job_id']}"))
        assert job["title"].startswith("Assistant Brand Manager")
        assert job["company"] == "Globex"
        listing = ok(await http.get("/api/v1/openings", params={"company": "globex"}))
        assert listing["items"][0]["job_id"] == made["job_id"]
        assert listing["items"][0]["mentions_mba"] is True  # read for the job

        document = await http.get(f"/api/v1/jobs/{made['job_id']}/document")
        assert "PGDM / MBA with 2 years in FMCG" in document.text
        assert "Source: https://globex.wd5.myworkdayjobs.com/" in document.text


async def test_everything_the_site_returns_is_kept_and_the_closing_date_is_used(
    db: DbContext, sites: FakeSites
) -> None:
    async with signed_in(db, role="admin") as http:
        await sync(http)
        listing = ok(await http.get("/api/v1/openings"))
        brand = next(i for i in listing["items"] if i["company_key"] == "globex")
        start = datetime.fromisoformat(sites.globex_start).replace(tzinfo=UTC)
        assert datetime.fromisoformat(brand["posted_at"]) == start  # exact, not "Yesterday"
        closes = datetime.fromisoformat(brand["closes_at"])
        assert closes.date().isoformat() == sites.globex_end
        assert (closes.hour, closes.minute) == (23, 59)  # open all of the last day
        assert not brand["closed"]
        acme = next(i for i in listing["items"] if i["company_key"] == "acme")
        assert acme["closes_at"] is None  # Greenhouse doesn't say

        async with db.sessionmaker() as session:
            rows = {
                key: (raw, raw_detail, employment)
                for key, raw, raw_detail, employment in await session.execute(
                    text("SELECT company_key, raw, raw_detail, employment_type FROM openings")
                )
            }
        raw, raw_detail, employment = rows["globex"]
        assert raw["postedOn"] == "Posted Yesterday" and raw["bulletFields"] == ["R9"]
        assert raw_detail["jobPostingInfo"]["jobReqId"] == "R9"
        assert employment == "Full time"
        assert rows["acme"][0]["content"].startswith("<p>") and rows["acme"][1] is None

        # The next sync reads only the list again: the exact date and the page stay.
        async with db.sessionmaker() as session:
            await session.execute(
                text("UPDATE opening_syncs SET started_at = started_at - interval '1 hour'")
            )
            await session.commit()
        await sync(http)
        # Checked in the database, before anything opens the opening (which would read
        # its page again and hide a lost one).
        async with db.sessionmaker() as session:
            kept = (
                await session.execute(
                    text(
                        "SELECT company_key, jsonb_typeof(raw_detail), posted_at FROM openings"
                        " ORDER BY company_key, external_id"
                    )
                )
            ).all()
        assert [(k, t) for k, t, _ in kept] == [
            ("acme", None),  # SQL NULL: Greenhouse has no page to read
            ("acme", None),
            ("globex", "object"),
        ]
        assert kept[-1][2] == start
        again = ok(await http.get(f"/api/v1/openings/{brand['id']}"))
        assert again["posted_at"] == brand["posted_at"]
        assert again["closes_at"] == brand["closes_at"]

        # Once the closing date passes it leaves the list and shows as closed to candidates.
        await http.put(f"/api/v1/openings/{brand['id']}/publish")
        async with db.sessionmaker() as session:
            await session.execute(
                text(
                    "UPDATE openings SET closes_at = now() - interval '1 minute'"
                    " WHERE company_key = 'globex'"
                )
            )
            await session.commit()
        ids = {i["id"] for i in ok(await http.get("/api/v1/openings"))["items"]}
        assert brand["id"] not in ids
        token = ok(await http.get("/api/v1/openings"))["board"]["token"]
        async with anonymous(db) as public:
            view = ok(await public.get(f"/api/v1/board/{token}"))
            assert [o["closed"] for o in view["openings"]] == [True]


MANUAL = {
    "title": "Management Trainee - Sales",
    "company": "Asian Paints",
    "sector": "FMCG & Consumer Goods",
    "location": "Mumbai, Maharashtra",
    "url": "https://forms.example.com/asian-paints-mt",
    "employment_type": "Full time",
    "closes_on": (NOW + timedelta(days=10)).date().isoformat(),
    "description": "Campus hiring for the MBA 2027 batch: a year across sales, trade"
    " marketing and supply chain, then a territory of your own. PGDM / MBA only.",
}


async def test_team_adds_an_opening_by_hand_and_candidates_see_it(
    db: DbContext, sites: FakeSites
) -> None:
    async with signed_in(db) as alice:
        added = ok(await alice.post("/api/v1/openings", json=MANUAL), 201)
        assert added["manual"] and added["can_edit"] and added["published"]
        assert added["added_by"] == "ali"
        assert added["role_family"] == "sales_bd" and added["mentions_mba"] is True
        assert added["closes_at"].startswith(MANUAL["closes_on"])
        # Typed "Mumbai, Maharashtra": shown and filtered like openings from sites.
        assert (added["location"], added["cities"]) == ("Mumbai", ["Mumbai"])
        assert added["employment_type"] == "Full time" and added["closed_reason"] is None

        # On the list with the rest, filterable by its company like any other.
        listing = ok(await alice.get("/api/v1/openings"))
        assert [i["title"] for i in listing["items"]] == ["Management Trainee - Sales"]
        assert {f["label"] for f in listing["facets"]["companies"]} == {"Asian Paints"}
        token = listing["board"]["token"]
        async with anonymous(db) as public:
            view = ok(await public.get(f"/api/v1/board/{token}"))
            assert [o["url"] for o in view["openings"]] == [MANUAL["url"]]
            one = ok(await public.get(f"/api/v1/board/{token}/openings/{added['id']}"))
            assert one["description"].startswith("Campus hiring")

        # A sync doesn't touch it.
        async with signed_in(db, "sync-admin@example.com", role="admin") as admin:
            await sync(admin)
        assert ok(await alice.get(f"/api/v1/openings/{added['id']}"))["closed"] is False

        # Bad input is refused with a reason.
        for bad in (
            {"url": "javascript:alert(1)"},
            {"closes_on": (NOW - timedelta(days=2)).date().isoformat()},
            {"description": "too short"},
        ):
            res = await alice.post("/api/v1/openings", json={**MANUAL, **bad})
            assert res.status_code == 422, res.text

        edited = ok(
            await alice.put(f"/api/v1/openings/{added['id']}", json={**MANUAL, "location": "Pune"})
        )
        assert edited["location"] == "Pune"

    # Another recruiter sees it but can't change it; an opening from a site can't be edited.
    async with signed_in(db, "bob@example.com") as bob:
        seen = ok(await bob.get(f"/api/v1/openings/{added['id']}"))
        assert seen["can_edit"] is False and seen["published"] is False  # not on Bob's page
        res = await bob.put(f"/api/v1/openings/{added['id']}", json=MANUAL)
        assert res.status_code == 403
        assert (await bob.post(f"/api/v1/openings/{added['id']}/close")).status_code == 403
        from_site = next(
            i for i in ok(await bob.get("/api/v1/openings"))["items"] if not i["manual"]
        )
        res = await bob.put(f"/api/v1/openings/{from_site['id']}", json=MANUAL)
        assert res.status_code == 403

    # An admin can; closing takes it off the list and shows it closed to candidates.
    async with db.sessionmaker() as session:
        await auth_service.upsert_user(
            session, email="ada@example.com", name="Ada", password="pw-123", role="admin"
        )
    async with signed_in(db, "ada@example.com") as ada:
        url = f"/api/v1/openings/{added['id']}"
        closed = ok(await ada.post(f"{url}/close"))
        assert (closed["closed"], closed["closed_reason"]) == (True, "closed_by_team")
        ids = {i["id"] for i in ok(await ada.get("/api/v1/openings"))["items"]}
        assert added["id"] not in ids
        assert ok(await ada.post(f"{url}/close"))["closed"] is True  # again: no change

        # Closed: it can't be published, and an edit leaves it closed.
        res = await ada.put(f"{url}/publish")
        assert res.status_code == 409 and res.json()["error"]["code"] == "OPENING_CLOSED"
        still = ok(await ada.put(url, json={**MANUAL, "title": "Management Trainee"}))
        assert still["title"] == "Management Trainee" and still["closed"] is True

        # Reopen is its own step.
        reopened = ok(await ada.post(f"{url}/reopen"))
        assert (reopened["closed"], reopened["closed_reason"]) == (False, None)
        ok(await ada.put(f"{url}/publish"))  # publishing makes the job too
        ok(await ada.post(f"{url}/close"))
    async with anonymous(db) as public:
        assert [
            (o["closed"], o["closed_reason"])
            for o in ok(await public.get(f"/api/v1/board/{token}"))["openings"]
        ] == [(True, "closed_by_team")]

    # Past its last day to apply it can't be reopened until that is moved.
    async with db.sessionmaker() as session:
        await session.execute(
            text("UPDATE openings SET closes_at = now() - interval '1 day' WHERE id = :id"),
            {"id": added["id"]},
        )
        await session.commit()
    async with signed_in(db, "ada@example.com") as ada:
        res = await ada.post(f"/api/v1/openings/{added['id']}/reopen")
        assert res.status_code == 422


async def test_rederive_and_show_work_from_what_is_stored(db: DbContext, sites: FakeSites) -> None:
    async with signed_in(db, role="admin") as http:
        await sync(http)
    calls = dict(sites.calls)
    async with db.sessionmaker() as session:
        # Someone hand-edits a shown field; rederive puts it back from the site's words.
        await session.execute(
            text("UPDATE openings SET location = 'x', cities = '{}' WHERE company_key = 'globex'")
        )
        await session.commit()
        changed = await openings_service.rederive(session, db.settings)
        assert changed["openings"] == 1 and changed["cities"] == 1
        assert (await openings_service.rederive(session, db.settings))["openings"] == 0
        brand = (
            await session.execute(text("SELECT id FROM openings WHERE company_key = 'globex'"))
        ).scalar_one()
        shown = await openings_service.describe(session, str(brand))
        assert shown is not None
        assert shown["opening"]["location"] == "Mumbai"
        assert shown["opening"]["location_raw"] == "Mumbai, India"
        assert "jobPostingInfo" in shown["raw_detail_keys"] and shown["closed"] is False
        url = shown["opening"]["url"]
        assert (await openings_service.describe(session, url))["opening"]["id"] == brand  # type: ignore[index]
        assert await openings_service.describe(session, "nothing") is None
    assert sites.calls == calls  # no site was read


async def test_jobs_are_the_published_openings(db: DbContext, sites: FakeSites) -> None:
    """Jobs lists exactly what candidates see; unpublishing archives the job (its data
    kept) and publishing again brings the same job back."""
    async with signed_in(db, role="admin") as http:
        await sync(http)
        items = ok(await http.get("/api/v1/openings"))["items"][:2]
        jobs = [ok(await http.put(f"/api/v1/openings/{i['id']}/publish"))["job_id"] for i in items]

        def ids(rows: list[dict[str, object]]) -> set[object]:
            return {r["id"] for r in rows}

        listed = ok(await http.get("/api/v1/jobs"))
        board = ok(await http.get("/api/v1/openings", params={"published": "true"}))
        assert ids(listed) == set(jobs) and board["board"]["count"] == len(listed)
        assert all(j["published"] and j["opening_id"] for j in listed)

        ok(await http.delete(f"/api/v1/openings/{items[0]['id']}/publish"), 204)
        assert ids(ok(await http.get("/api/v1/jobs"))) == {jobs[1]}
        archived = ok(await http.get("/api/v1/jobs", params={"archived": "true"}))
        assert ids(archived) == {jobs[0]} and not archived[0]["published"]
        assert ok(await http.get(f"/api/v1/jobs/{jobs[0]}"))["published"] is False

        back = ok(await http.put(f"/api/v1/openings/{items[0]['id']}/publish"))
        assert back["job_id"] == jobs[0]
        assert ids(ok(await http.get("/api/v1/jobs"))) == set(jobs)
        assert ok(await http.get("/api/v1/jobs", params={"archived": "true"})) == []


async def test_openings_published_before_get_their_job(db: DbContext, sites: FakeSites) -> None:
    """Backfill (CLI `openings publish-jobs`): an opening published the old way gets its
    publisher's job; running it again makes nothing new."""
    async with signed_in(db, "ada@example.com", role="admin") as http:
        await sync(http)
        item = ok(await http.get("/api/v1/openings"))["items"][0]
        # The old way: shown on the board without a job.
        async with db.sessionmaker() as session:
            owner = await auth_service.get_user_by_email(session, "ada@example.com")
            assert owner is not None
            await openings_service.set_published(session, owner, UUID(item["id"]), published=True)
        assert ok(await http.get("/api/v1/jobs")) == []
        async with db.sessionmaker() as session:
            made, skipped = await openings_service.jobs_for_published(
                session, get_storage(), db.settings
            )
        assert (made, skipped) == (1, [])
        [job] = ok(await http.get("/api/v1/jobs"))
        assert job["title"]
        async with db.sessionmaker() as session:
            again = await openings_service.jobs_for_published(session, get_storage(), db.settings)
        assert again == (0, [])
