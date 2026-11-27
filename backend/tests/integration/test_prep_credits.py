"""YouTube credits (and Google News calls) are spent once per search, kept for good:
- any number of candidates / recruiters opening a pack call no source;
- the same JD again (another job, another account, months later) reuses the searches;
- only the recruiter's Refresh asks again, and a Refresh that fails keeps what it had."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import text

from tests.integration.test_portal_api import anonymous, application, event, report
from tests.integration.test_prep_api import JD_TEXT, Env, fetches, ok, ready_job, signed_in
from tests.integration.test_prep_api import env as env


def calls(env: Env) -> int:
    return len(env.web.requests)


async def make_refresh_allowed(env: Env) -> None:
    """Pretend the last gathering was a day ago (Refresh waits 6 h)."""
    async with env.db.sessionmaker() as session:
        await session.execute(
            text("UPDATE prep_fetches SET created_at = created_at - interval '1 day'")
        )
        await session.commit()


async def test_opening_a_pack_never_calls_a_source(env: Env) -> None:
    async with signed_in(env.db) as http, anonymous(env) as candidate:
        job, jc = await application(env, http)
        await env.worker.run_until_idle()  # the resume's scoring (an LLM call, not a source)
        token = (await ok(await http.post(f"/api/v1/jobs/{job['id']}/candidates/{jc}/invite")))[
            "token"
        ]
        before = calls(env)
        for _ in range(5):  # several candidates / visits, the recruiter's tab, the drill-down
            await ok(await candidate.get(f"/api/v1/portal/{token}"))
            visit = report(str(uuid.uuid4()), [event("open"), event("active", seconds=10)])
            await ok(await candidate.post(f"/api/v1/portal/{token}/events", json=visit), 204)
            await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
            await ok(await http.get(f"/api/v1/jobs/{job['id']}/engagement"))
        assert await env.worker.run_until_idle() == 0  # nothing was queued
        assert calls(env) == before


async def test_the_same_jd_spends_credits_once_even_months_later(env: Env) -> None:
    async with signed_in(env.db) as alice:
        await ready_job(env, alice)
    [first] = await fetches(env.db)
    assert first[2] == 8  # yt_units: 6 searches + videos.list + channels.list (1 unit each)
    youtube = env.web.count("www.googleapis.com")
    news = env.web.count("news.google.com")

    # The stored searches are two months old: still reused (no expiry).
    async with env.db.sessionmaker() as session:
        await session.execute(
            text(
                """UPDATE prep_fetches SET searches = (
                     SELECT jsonb_agg(s || jsonb_build_object(
                       'searched_at', (now() - interval '60 days')::text))
                     FROM jsonb_array_elements(searches) s)"""
            )
        )
        await session.commit()

    # Another account adds the same JD: a new job, the same searches.
    async with signed_in(env.db, "bob@example.com") as bob:
        job = await ok(await bob.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
        # The JD's reading is reused too (same text), so only the pack is gathered.
        assert await env.worker.run_until_idle() == 1
        pack = await ok(await bob.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "ready" and len(pack["role_videos"]) == 6
    assert env.web.count("www.googleapis.com") == youtube  # no YouTube credits
    assert env.web.count("news.google.com") == news
    _, second = await fetches(env.db)
    assert second[2] == 0 and second[1]["cached_queries"] == 11 and second[1]["fresh"] is False


async def test_refresh_asks_again_and_keeps_videos_if_youtube_fails(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        youtube = env.web.count("www.googleapis.com")

        # Refresh = "give me the latest": every search is asked again.
        await make_refresh_allowed(env)
        await ok(await http.post(f"/api/v1/jobs/{job['id']}/prep/refresh"))
        assert await env.worker.run_until_idle() == 1
        # 6 searches + videos.list + channels.list
        assert env.web.count("www.googleapis.com") == youtube + 8
        latest = (await fetches(env.db))[-1]
        assert latest[1]["fresh"] is True and latest[1]["cached_queries"] == 0
        assert latest[2] == 8

        # Refresh again with YouTube's quota used up: the videos found before stay.
        await make_refresh_allowed(env)
        env.web.youtube_status = 403
        await ok(await http.post(f"/api/v1/jobs/{job['id']}/prep/refresh"))
        assert await env.worker.run_until_idle() == 1
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["status"] == "ready"
        assert len(pack["role_videos"]) == 6 and all(len(t["videos"]) == 3 for t in pack["topics"])
        assert pack["notes"] == [
            "YouTube couldn't be searched just now (e.g. the daily quota is used up), so the "
            "videos found before are shown."
        ]
        # The kept results are not recorded as a new search, so they never look newer.
        async with env.db.sessionmaker() as session:
            searched = (
                await session.execute(
                    text(
                        """SELECT s->>'searched_at', s->>'cached' FROM prep_fetches f,
                           jsonb_array_elements(f.searches) s
                           WHERE s->>'provider' = 'youtube'
                           ORDER BY f.created_at DESC LIMIT 1"""
                    )
                )
            ).one()
        assert searched[1] == "true"
        assert datetime.fromisoformat(searched[0]) < datetime.now(UTC)
