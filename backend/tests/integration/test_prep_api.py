"""Interview-prep packs end to end: job parse -> queued fetch -> worker -> API, with a fake
web (Google News RSS + YouTube Data API) instead of the network."""

import hashlib
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, ClassVar
from xml.sax.saxutils import escape

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text

from app.llm.client import LLMClient
from app.main import create_app
from app.services import auth_service
from app.services.prep_service import PrepGatherer
from app.services.worker import Worker
from tests.conftest import DbContext
from tests.fakes import HAIKU, FakeAnthropic, claude_message, seed_haiku_price

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"
RUBRIC = {
    **json.loads((FIXTURES / "llm" / "synthetic_jd_backend.rubric.json").read_text()),
    "company": "Acme Analytics",
    "industry": "analytics",
}
JD_TEXT = """Senior Backend Engineer (Python)
Acme Analytics - Remote (EU time zones)

We build the analytics platform behind thousands of online stores.
- 5+ years of professional software engineering experience
- 3+ years building production APIs in Python (FastAPI or Django)
- Strong PostgreSQL skills: schema design, query tuning, migrations
- AWS (ECS, RDS) in production
"""
QUOTED = re.compile(r'"([^"]+)"')


class FakeWeb:
    """Google News answers with headlines about the quoted term (plus one off-topic one);
    YouTube with three videos per search, one of them a Short."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.news_status = 200
        self.youtube_status = 200
        self.details_status = 200  # videos.list only
        # videos.list answer per video id, merged over the default (e.g. now age-restricted).
        self.video_overrides: dict[str, dict[str, Any]] = {}

    shared_video = False  # every YouTube search also returns one common video
    # Every YouTube search also returns, ranked first, videos the content rules must drop:
    # {id suffix: (title suffix, details override)}.
    bad_videos = False
    BAD: ClassVar[dict[str, tuple[str | None, dict[str, Any]]]] = {
        "agegate001": ("", {"contentDetails": {"duration": "PT9M",
                            "contentRating": {"ytRating": "ytAgeRestricted"}}}),
        "musicvid02": ("", {"snippet": {"categoryId": "10", "liveBroadcastContent": "none"}}),
        "vulgar0003": (" sexy edition", {}),
        "fewview004": ("", {"statistics": {"viewCount": "12"}}),
        "offtopic05": (None, {}),  # title: "Fans react to the big game"
    }  # fmt: skip

    def count(self, host: str) -> int:
        return sum(1 for r in self.requests if r.url.host == host)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == "news.google.com":
            if self.news_status != 200:
                return httpx.Response(self.news_status)
            q = request.url.params["q"]
            term = QUOTED.search(q)
            return httpx.Response(200, text=self._rss(term.group(1) if term else "x", q))
        if request.url.host == "www.wikidata.org":
            return httpx.Response(200, json=self._wikidata(request))
        if request.url.host == "en.wikipedia.org":
            return httpx.Response(
                200,
                json={
                    "extract": "Acme Analytics is a  software company.",
                    "content_urls": {
                        "desktop": {"page": "https://en.wikipedia.org/wiki/Acme_Analytics"}
                    },
                },
            )
        if self.youtube_status != 200:
            body = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
            return httpx.Response(self.youtube_status, json=body)
        if request.url.path.endswith("/channels"):
            ids = request.url.params["id"].split(",")
            return httpx.Response(
                200,
                json={
                    "items": [{"id": c, "statistics": {"subscriberCount": "250000"}} for c in ids]
                },
            )
        if request.url.path.endswith("/search"):
            base = hashlib.sha1(request.url.params["q"].encode()).hexdigest()[:9]  # noqa: S324
            return httpx.Response(200, json=self._search(base, request.url.params["q"]))
        if self.details_status != 200:
            return httpx.Response(
                self.details_status, json={"error": {"errors": [{"reason": "quotaExceeded"}]}}
            )
        ids = request.url.params["id"].split(",")
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": vid,
                        "contentDetails": {"duration": "PT50S" if vid.endswith("s") else "PT9M"},
                        "statistics": {"viewCount": "123456"},
                        "status": {"privacyStatus": "public", "embeddable": True},
                        "snippet": {
                            "categoryId": "27",
                            "liveBroadcastContent": "none",
                            "channelId": "UCprepchannel",
                            "defaultAudioLanguage": "en",
                        },
                    }
                    | FakeWeb.BAD.get(vid, (None, {}))[1]
                    | self.video_overrides.get(vid, {})
                    for vid in ids
                    if self.video_overrides.get(vid) != {"gone": True}
                ]
            },
        )

    @staticmethod
    def _wikidata(request: httpx.Request) -> dict[str, Any]:
        """Acme Analytics exists (a company item with facts); nothing else does."""
        params = request.url.params
        if params["action"] == "wbsearchentities":
            if params["search"] != "Acme Analytics":
                return {"search": []}
            return {"search": [{"id": "Q1", "label": "Acme Analytics"}]}
        if params["props"] == "labels":
            names = {"Q10": "Berlin", "Q11": "Jane Doe", "Q12": "data analytics", "Q4917": "x"}
            return {
                "entities": {
                    i: {"id": i, "labels": {"en": {"value": names[i]}}}
                    for i in params["ids"].split("|")
                }
            }

        def item(prop: str, qid: str) -> dict[str, Any]:
            return {prop: [{"rank": "normal", "mainsnak": {"datavalue": {"value": {"id": qid}}}}]}

        dated = {"P585": [{"datavalue": {"value": {"time": "+2024-00-00T00:00:00Z"}}}]}
        claims: dict[str, Any] = {
            **item("P159", "Q10"),
            **item("P169", "Q11"),
            **item("P452", "Q12"),
            "P571": [
                {
                    "rank": "normal",
                    "mainsnak": {
                        "datavalue": {"value": {"time": "+2015-00-00T00:00:00Z", "precision": 9}}
                    },
                }
            ],
            "P2139": [
                {
                    "rank": "normal",
                    "qualifiers": dated,
                    "mainsnak": {
                        "datavalue": {
                            "value": {
                                "amount": "+120000000",
                                "unit": "http://www.wikidata.org/entity/Q4917",
                            }
                        }
                    },
                }
            ],
        }
        return {
            "entities": {
                "Q1": {
                    "id": "Q1",
                    "labels": {"en": {"value": "Acme Analytics"}},
                    "descriptions": {"en": {"value": "analytics software company"}},
                    "sitelinks": {"enwiki": {"title": "Acme Analytics"}},
                    "claims": claims,
                }
            }
        }

    @staticmethod
    def _rss(term: str, q: str) -> str:
        titles = [
            f"{term} and PostgreSQL in production - Tech Weekly",
            f"How backend teams use {term} - Dev Journal",
            "Fans react to the big game - Sports Daily",
        ]
        items = "".join(
            f"<item><title>{escape(t)}</title><link>https://news.google.com/rss/articles/"
            f"{i}{hashlib.sha1(q.encode()).hexdigest()[:12]}</link>"  # noqa: S324
            "<pubDate>Mon, 23 Nov 2026 08:00:00 GMT</pubDate>"
            f"<source url='https://example.com'>{escape(t.rsplit(' - ', 1)[1])}</source></item>"
            for i, t in enumerate(titles)
        )
        return f"<rss><channel>{items}</channel></rss>"

    @staticmethod
    def _search(base: str, q: str) -> dict[str, Any]:
        return {
            "items": (
                [
                    {
                        "id": {"kind": "youtube#video", "videoId": "shared00001"},
                        "snippet": {"title": f"{q} (shared)", "channelTitle": "Prep Channel"},
                    }
                ]
                if FakeWeb.shared_video
                else []
            )
            + (
                [
                    {
                        "id": {"kind": "youtube#video", "videoId": vid},
                        "snippet": {
                            "title": "Fans react to the big game" if tail is None else q + tail,
                            "channelTitle": "Some Channel",
                            "publishedAt": "2025-06-01T00:00:00Z",
                        },
                    }
                    for vid, (tail, _) in FakeWeb.BAD.items()
                ]
                if FakeWeb.bad_videos
                else []
            )
            + [
                {
                    "id": {"kind": "youtube#video", "videoId": f"{base}{suffix}"},
                    "snippet": {
                        "title": f"{q} #{n}",
                        "channelTitle": "Prep Channel",
                        "publishedAt": "2025-06-01T00:00:00Z",
                        "thumbnails": {"medium": {"url": f"https://i.ytimg.com/{base}.jpg"}},
                    },
                }
                for n, suffix in enumerate(("a1", "b2", "c3", "ds"))  # ...ds = a Short
            ]
        }


class Env:
    def __init__(self, db: DbContext, web: FakeWeb) -> None:
        self.db, self.web, self.fake = db, web, FakeAnthropic()
        llm = LLMClient(
            db.settings, db.sessionmaker, db.storage, anthropic_transport=self.fake.transport
        )
        prep = PrepGatherer(
            db.settings,
            db.sessionmaker,
            transport=httpx.MockTransport(web),
            wikimedia_gap_seconds=0,
        )
        self.worker = Worker(db.settings, db.sessionmaker, db.storage, llm, prep=prep)


@pytest.fixture
async def env(db: DbContext) -> Env:
    db.settings.anthropic_api_key = SecretStr("k")
    db.settings.llm_default_model = HAIKU
    db.settings.prep_enabled = True
    db.settings.youtube_api_key = SecretStr("yt-test-key")
    await seed_haiku_price(db.sessionmaker)
    async with db.sessionmaker() as session:
        for email in ("alice@example.com", "bob@example.com"):
            await auth_service.upsert_user(session, email=email, name=email[:3], password="pw-123")
    return Env(db, FakeWeb())


@asynccontextmanager
async def signed_in(db: DbContext, email: str = "alice@example.com") -> AsyncIterator[AsyncClient]:
    app = create_app(db.settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        res = await http.post("/api/v1/auth/login", json={"email": email, "password": "pw-123"})
        assert res.status_code == 200, res.text
        yield http


async def ok(res: Any, status: int = 200) -> Any:
    assert res.status_code == status, res.text
    return res.json() if res.content else None


async def fetches(db: DbContext) -> list[Any]:
    async with db.sessionmaker() as session:
        rows = await session.execute(
            text(
                "SELECT status, timings, yt_units, duration_ms, notes, error_code, result_count "
                "FROM prep_fetches ORDER BY created_at"
            )
        )
        return list(rows)


async def ready_job(env: Env, http: AsyncClient) -> dict[str, Any]:
    env.fake.add(claude_message(RUBRIC))
    job = await ok(await http.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
    assert await env.worker.run_until_idle() == 2  # parse the JD, then gather the prep pack
    return job


async def test_a_ready_job_gets_a_prep_pack(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        detail = await ok(await http.get(f"/api/v1/jobs/{job['id']}"))
        # Prefilled from the rubric (jd_parse.v4).
        assert (detail["company"], detail["industry"]) == ("Acme Analytics", "analytics")
        assert "industry" not in (await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep")))

        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "ready" and not pack["updating"] and pack["notes"] == []
        assert pack["company"] == "Acme Analytics"
        # Key results by theme; off-topic headlines ("Fans react ...") are dropped.
        themes = pack["company_updates"]
        assert [t["topic"] for t in themes] == [
            "Finances & funding",
            "Launches & products",
            "Leadership & strategy",
        ]
        for theme in themes:
            assert [n["source_name"] for n in theme["news"]] == ["Tech Weekly", "Dev Journal"]
            assert all("Acme Analytics" in n["title"] for n in theme["news"])
        # Company profile from Wikidata + Wikipedia, every figure with its date.
        profile = pack["company_profile"]
        assert profile["name"] == "Acme Analytics" and not pack["company_profile_hidden"]
        assert (profile["headquarters"], profile["ceo"], profile["industry"]) == (
            "Berlin",
            "Jane Doe",
            "data analytics",
        )
        assert profile["founded_year"] == 2015
        assert profile["revenue"] == {"amount": "120000000.00", "currency": "USD", "as_of": "2024"}
        assert profile["summary"] == "Acme Analytics is a software company."
        assert profile["wikidata_url"] == "https://www.wikidata.org/wiki/Q1"
        assert profile["wikipedia_url"] == "https://en.wikipedia.org/wiki/Acme_Analytics"
        # The role's own videos, then how the company interviews.
        assert len(pack["role_videos"]) == 6
        assert "Acme Analytics interview experience" in pack["role_videos"][3]["title"]
        # The job's skills, then the HR round every job shares.
        assert [t["topic"] for t in pack["topics"]] == [
            "Python",
            "PostgreSQL",
            "AWS",
            "HR interview",
        ]
        python = pack["topics"][0]
        assert len(python["videos"]) == 3
        assert all(v["duration_seconds"] == 540 for v in python["videos"])  # no Shorts
        assert all(
            v["url"].startswith("https://www.youtube.com/watch?v=") for v in python["videos"]
        )
        # "Python" is ambiguous: only headlines that also name a co-skill or role word
        # (PostgreSQL, "backend"); "Fans react to the big game" never shows.
        assert [n["title"] for n in python["news"]] == [
            "Python and PostgreSQL in production",
            "How backend teams use Python",
        ]
        urls = [
            i["url"]
            for i in [*pack["role_videos"]]
            + [i for t in themes for i in t["news"]]
            + [i for t in pack["topics"] for i in t["videos"] + t["news"]]
        ]
        assert len(urls) == len(set(urls))

        # Another account can't see it.
        async with signed_in(env.db, "bob@example.com") as other:
            assert (await other.get(f"/api/v1/jobs/{job['id']}/prep")).status_code == 404

    [fetch] = await fetches(env.db)
    status, timings, yt_units, duration_ms, notes, error_code, result_count = fetch
    assert status == "ready" and error_code is None and notes == []
    # search.list costs 1 unit from its own bucket (counted apart); videos.list 1 unit.
    # 6 searches (role, 3 skills, HR, company interview) + videos.list + channels.list
    assert yt_units == 6 + 1 + 1
    assert timings["yt_searches"] == 6
    assert {"news_ms", "yt_search_ms", "yt_videos_ms", "company_ms", "total_ms"} <= set(timings)
    assert duration_ms is not None and duration_ms >= 0
    assert result_count == len(urls)


async def test_refresh_is_rate_limited_and_repeated_searches_are_reused(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        res = await http.post(f"/api/v1/jobs/{job['id']}/prep/refresh")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "PREP_REFRESH_TOO_SOON"
        assert res.json()["error"]["details"]["next_refresh_at"]

        youtube_calls = env.web.count("www.googleapis.com")
        news_calls = env.web.count("news.google.com")
        # A new company means new searches: allowed at once, and queued.
        updated = await ok(
            await http.patch(f"/api/v1/jobs/{job['id']}", json={"company": "  Globex  "})
        )
        # Only the fields sent change: the industry stays.
        assert updated["company"] == "Globex" and updated["industry"] == "analytics"
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "queued" and pack["updating"]  # old content still shown
        assert pack["company_updates"] and pack["company_profile"]["name"] == "Acme Analytics"
        assert await env.worker.run_until_idle() == 1

        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "ready"
        assert all("Globex" in n["title"] for t in pack["company_updates"] for n in t["news"])
        # No Wikidata item is certainly "Globex": no profile, and the recruiter is told.
        assert pack["company_profile"] is None
        assert any("No public company profile" in n for n in pack["notes"])
    # Skill videos and news came from the previous fetch: only the company was searched
    # (its news, and how it interviews: search + videos.list + channels.list).
    assert env.web.count("www.googleapis.com") == youtube_calls + 3
    assert env.web.count("news.google.com") == news_calls + 3  # three themes
    _, second = await fetches(env.db)
    assert second[2] == 3  # yt_units: only the new company's interview videos (1 + 1 + 1)
    assert second[1]["cached_queries"] == 7  # 5 video (role, 3 skills, HR) + 2 skill-news reused


async def test_missing_youtube_key_and_dead_sources(env: Env) -> None:
    env.db.settings.youtube_api_key = None
    env.worker = Worker(
        env.db.settings,
        env.db.sessionmaker,
        env.db.storage,
        env.worker.client,
        prep=PrepGatherer(
            env.db.settings,
            env.db.sessionmaker,
            transport=httpx.MockTransport(env.web),
            wikimedia_gap_seconds=0,
        ),
    )
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        # News still works; the recruiter is told why there are no videos.
        assert pack["status"] == "ready" and pack["company_updates"]
        assert pack["role_videos"] == [] and all(t["videos"] == [] for t in pack["topics"])
        assert pack["notes"] == ["Videos are off: add a YouTube Data API key (YOUTUBE_API_KEY)."]
        assert env.web.count("www.googleapis.com") == 0

        # Every source down (and nothing cached) -> the gathering fails, with its time
        # and the reason kept.
        env.web.news_status = 503
        env.db.settings.prep_news_cache_hours = 0
        env.db.settings.prep_video_cache_hours = 0
        await ok(await http.patch(f"/api/v1/jobs/{job['id']}", json={"company": "Initech"}))
        assert await env.worker.run_until_idle() == 1
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "failed"
        assert pack["error_message"] == "No source could be searched"
        assert pack["company_updates"]  # the last good pack is still shown
    last = (await fetches(env.db))[-1]
    assert last[0] == "failed" and last[5] == "PREP_SOURCES_UNAVAILABLE"
    assert last[3] is not None and "news_ms" in last[1]


async def test_company_profile_is_cached_and_can_be_hidden(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        wikidata_calls = env.web.count("www.wikidata.org")
        assert wikidata_calls > 0

        # Wrong company? The recruiter hides it; nothing is gathered again.
        await ok(
            await http.patch(f"/api/v1/jobs/{job['id']}", json={"company_profile_hidden": True})
        )
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["company_profile"] is None and pack["company_profile_hidden"]
        assert pack["status"] == "ready" and pack["company_updates"]

        # A second job at the same company reuses the stored profile (no Wikimedia calls).
        env.fake.add(claude_message({**RUBRIC, "title": "Data Engineer"}))
        other = await ok(
            await http.post("/api/v1/jobs", data={"jd_text": JD_TEXT + "\nAlso Spark."}), 201
        )
        assert await env.worker.run_until_idle() == 2
        pack = await ok(await http.get(f"/api/v1/jobs/{other['id']}/prep"))
        assert pack["company_profile"]["name"] == "Acme Analytics"
        assert env.web.count("www.wikidata.org") == wikidata_calls


async def fetch_rows(db: DbContext, sql: str) -> list[Any]:
    async with db.sessionmaker() as session:
        return list(await session.execute(text(sql)))


async def test_new_company_while_gathering_is_queued_not_lost(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        # A gathering is running (it read the old company when it started).
        async with env.db.sessionmaker() as session:
            await session.execute(text("UPDATE prep_fetches SET status = 'fetching'"))
            await session.commit()
        await ok(await http.patch(f"/api/v1/jobs/{job['id']}", json={"company": "Initech"}))
        statuses = [r[0] for r in await fetch_rows(env.db, "SELECT status FROM prep_fetches")]
        assert sorted(statuses) == ["fetching", "queued"]
        # Another edit while one is already waiting adds nothing.
        await ok(await http.patch(f"/api/v1/jobs/{job['id']}", json={"company": "Initrode"}))
        assert len(await fetch_rows(env.db, "SELECT 1 FROM prep_fetches")) == 2


async def test_long_industry_from_the_model_is_clipped(env: Env) -> None:
    long_industry = "enterprise analytics software for " + "very " * 25 + "large retailers"
    env.fake.add(claude_message({**RUBRIC, "industry": long_industry}))
    async with signed_in(env.db) as http:
        job = await ok(await http.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
        await env.worker.run_until_idle()
        detail = await ok(await http.get(f"/api/v1/jobs/{job['id']}"))
        assert 0 < len(detail["industry"]) <= 60


async def test_cleared_company_stays_cleared_and_explicit_hide_wins(env: Env) -> None:
    env.fake.add(claude_message(RUBRIC))
    async with signed_in(env.db) as http:
        job = await ok(await http.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
        # Cleared before the JD is parsed (e.g. it names a staffing agency) ...
        await ok(await http.patch(f"/api/v1/jobs/{job['id']}", json={"company": ""}))
        await env.worker.run_until_idle()
        detail = await ok(await http.get(f"/api/v1/jobs/{job['id']}"))
        assert detail["status"] == "ready" and detail["company"] is None  # ... not put back
        assert env.web.count("www.wikidata.org") == 0
        # A new company and "hide" in the same request: the explicit hide is kept.
        await ok(
            await http.patch(
                f"/api/v1/jobs/{job['id']}",
                json={"company": "Acme Analytics", "company_profile_hidden": True},
            )
        )
        await env.worker.run_until_idle()
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["company_profile_hidden"] and pack["company_profile"] is None


async def test_failed_gathering_can_be_retried_at_once(env: Env) -> None:
    env.db.settings.youtube_api_key = None
    env.web.news_status = 429
    env.worker = Worker(
        env.db.settings,
        env.db.sessionmaker,
        env.db.storage,
        env.worker.client,
        prep=PrepGatherer(
            env.db.settings,
            env.db.sessionmaker,
            transport=httpx.MockTransport(env.web),
            wikimedia_gap_seconds=0,
        ),
    )
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "failed" and pack["next_refresh_at"] is None
        # Nothing was spent, so Refresh is allowed straight away (no 409).
        env.web.news_status = 200
        pack = await ok(await http.post(f"/api/v1/jobs/{job['id']}/prep/refresh"))
        assert pack["status"] == "queued"
        assert await env.worker.run_until_idle() == 1
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "ready" and pack["next_refresh_at"] is not None


async def test_shared_results_show_once_but_every_search_is_cached_whole(env: Env) -> None:
    FakeWeb.shared_video = True
    try:
        async with signed_in(env.db) as http:
            job = await ready_job(env, http)
            pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
            videos = pack["role_videos"] + [v for t in pack["topics"] for v in t["videos"]]
            urls = [v["url"] for v in videos]
            assert urls.count("https://www.youtube.com/watch?v=shared00001") == 1
            assert len(urls) == len(set(urls))
            # Stored per search: every YouTube search kept its own 3 results.
            searches = (await fetch_rows(env.db, "SELECT searches FROM prep_fetches"))[0][0]
            yt = [s for s in searches if s["provider"] == "youtube"]
            assert [s["count"] for s in yt] == [3] * 6 and not any(s["cached"] for s in yt)

            # A second job with the same skills: every search is reused, none repeated,
            # and the reused entries keep the original search time.
            calls = env.web.count("www.googleapis.com")
            env.fake.add(claude_message({**RUBRIC, "title": "Senior Backend Engineer II"}))
            other = await ok(
                await http.post("/api/v1/jobs", data={"jd_text": JD_TEXT + "\nTeam B."}), 201
            )
            assert await env.worker.run_until_idle() == 2
            # Only the new role search ran (search + videos.list + channels.list); the
            # skills, the HR round and the company's interview videos were reused.
            assert env.web.count("www.googleapis.com") == calls + 3
            pack2 = await ok(await http.get(f"/api/v1/jobs/{other['id']}/prep"))
            assert [len(t["videos"]) for t in pack2["topics"]] == [
                len(t["videos"]) for t in pack["topics"]
            ]
            second = (
                await fetch_rows(env.db, "SELECT searches FROM prep_fetches ORDER BY created_at")
            )[1][0]
            reused = {s["query"]: s for s in second if s["cached"]}
            first = {s["query"]: s for s in searches}
            assert reused and all(
                s["searched_at"] == first[q]["searched_at"] for q, s in reused.items()
            )
    finally:
        FakeWeb.shared_video = False


async def test_videos_without_details_are_never_shown_or_cached(env: Env) -> None:
    env.web.details_status = 403
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        # Without YouTube's facts (age rating, category, ...) nothing can be checked.
        assert pack["role_videos"] == [] and all(t["videos"] == [] for t in pack["topics"])
        searches = (await fetch_rows(env.db, "SELECT searches FROM prep_fetches"))[0][0]
        yt = [s for s in searches if s["provider"] == "youtube"]
        assert yt and all(s["error"] == "details_quota_exceeded" for s in yt)
        # The next job searches again (nothing unchecked was cached).
        env.web.details_status = 200
        calls = env.web.count("www.googleapis.com")
        env.fake.add(claude_message({**RUBRIC, "title": "Senior Backend Engineer II"}))
        await ok(await http.post("/api/v1/jobs", data={"jd_text": JD_TEXT + "\nTeam C."}), 201)
        assert await env.worker.run_until_idle() == 2
        # All 6 searches again (none was cached unchecked) + videos.list + channels.list
        assert env.web.count("www.googleapis.com") == calls + 8
