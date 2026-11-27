"""Every outside call is traceable (who, why, which job), and stored YouTube data is renewed
before 30 days and never kept longer (ADR-0011)."""

from typing import Any

from sqlalchemy import text

from app.services import api_calls_report
from tests.integration.test_prep_api import (
    JD_TEXT,
    Env,
    fetch_rows,
    ok,
    ready_job,
    signed_in,
)
from tests.integration.test_prep_api import env as env

AGED = "UPDATE prep_resources SET checked_at = now() - make_interval(days => {days}) " \
    "WHERE provider = 'youtube'"  # fmt: skip


async def api_calls(env: Env, where: str = "true") -> list[Any]:
    return await fetch_rows(
        env.db,
        f"""SELECT a.service, a.operation, a.trigger, u.email, a.job_id, a.prep_fetch_id,
               a.units, a.outcome, a.path, a.detail::text, a.origin
            FROM api_calls a LEFT JOIN users u ON u.id = a.user_id
            WHERE {where} ORDER BY a.created_at""",  # noqa: S608 - test-only fixed SQL
    )


async def run(env: Env, sql: str) -> None:
    async with env.db.sessionmaker() as session:
        await session.execute(text(sql))
        await session.commit()


async def test_every_outside_call_records_who_and_why(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
    rows = await api_calls(env)
    [fetch_id] = [r[0] for r in await fetch_rows(env.db, "SELECT id FROM prep_fetches")]
    by_op = {(r[0], r[1]) for r in rows}
    assert {("youtube", "search.list"), ("youtube", "videos.list")} <= by_op
    assert ("google_news", "rss_search") in by_op
    assert any(service == "wikimedia" for service, _ in by_op)
    # One request, one row: the same count the fake web saw.
    assert len(rows) == len(env.web.requests)
    for (
        service,
        _,
        trigger,
        email,
        job_id,
        prep_fetch_id,
        units,
        outcome,
        path,
        detail,
        origin,
    ) in rows:
        assert (trigger, email, str(job_id), prep_fetch_id) == (
            "jd_ready",
            "alice@example.com",
            job["id"],
            fetch_id,
        )
        assert outcome == "ok" and origin == "worker"
        assert units == (1 if service == "youtube" else None)
        assert "yt-test-key" not in path + detail  # the key is never stored
    searches = [r for r in rows if r[1] == "search.list"]
    assert len(searches) == 6 and all('"q":' in r[9] for r in searches)

    # The model call that read the JD: the same who and why.
    [llm] = await fetch_rows(
        env.db,
        "SELECT l.trigger, u.email, l.job_id FROM llm_calls l JOIN users u ON u.id = l.user_id",
    )
    assert (llm[0], llm[1], str(llm[2])) == ("jd_parse", "alice@example.com", job["id"])


async def test_refresh_and_refusals_are_recorded_for_the_recruiter(env: Env) -> None:
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        await run(env, "UPDATE prep_fetches SET created_at = created_at - interval '1 day'")
        env.web.youtube_status = 403
        await ok(await http.post(f"/api/v1/jobs/{job['id']}/prep/refresh"))
        assert await env.worker.run_until_idle() == 1
    refresh = await api_calls(env, "a.trigger = 'refresh'")
    assert refresh and all(r[3] == "alice@example.com" for r in refresh)
    refused = [r for r in refresh if r[0] == "youtube"]
    assert refused and all(r[7] == "quotaExceeded" and r[6] == 1 for r in refused)
    [(trigger, who)] = await fetch_rows(
        env.db,
        """SELECT f.trigger, u.email FROM prep_fetches f JOIN users u ON u.id = f.requested_by
           ORDER BY f.created_at DESC LIMIT 1""",
    )
    assert (trigger, who) == ("refresh", "alice@example.com")

    # The report answers "who spent what": the user, the reason, the refused calls.
    async with env.db.sessionmaker() as session:
        sections = await api_calls_report.build(
            session, env.db.settings, api_calls_report.Filters(service="youtube")
        )
    out = api_calls_report.render(sections, api_calls_report.Filters(service="youtube"))
    assert "alice@example.com" in out and "refresh" in out and "quotaExceeded" in out
    assert "search.list" in out and "(no data)" in out.split("== Not attributed")[1][:200]


async def test_videos_are_rechecked_without_a_search(env: Env) -> None:
    env.db.settings.prep_recheck_poll_minutes = 0
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        await run(env, AGED.format(days=26))
        videos = await fetch_rows(
            env.db, "SELECT url, title FROM prep_resources WHERE provider = 'youtube'"
        )
        gone = videos[0][0].split("v=")[1]
        renamed_url, renamed_title = videos[1]
        renamed = renamed_url.split("v=")[1]
        env.web.video_overrides[gone] = {
            "contentDetails": {"duration": "PT9M", "contentRating": {"ytRating": "ytAgeRestricted"}}
        }
        env.web.video_overrides[renamed] = {
            "snippet": {
                "categoryId": "27",
                "liveBroadcastContent": "none",
                "title": f"{renamed_title} (2026 edition)",
            },
            "statistics": {"viewCount": "99999"},
        }
        before = len(env.web.requests)

        assert await env.worker.run_until_idle() == 1  # one gathering re-checked
        new = env.web.requests[before:]
        assert [r.url.path for r in new] == ["/youtube/v3/videos"]  # no search
        calls = await api_calls(env, "a.trigger = 'recheck'")
        assert [(r[1], r[3], str(r[4]), r[6]) for r in calls] == [
            ("videos.list", None, job["id"], 1)
        ]
        # Renewed rows: new title and views, checked now; the age-restricted one is gone.
        rows = {
            r[0]: r
            for r in await fetch_rows(
                env.db,
                """SELECT url, title, view_count, checked_at > now() - interval '1 minute'
                   FROM prep_resources WHERE provider = 'youtube'""",
            )
        }
        assert not any(gone in url for url in rows)
        assert rows[renamed_url][1:] == (f"{renamed_title} (2026 edition)", 99999, True)
        assert all(r[3] for r in rows.values())
        [log] = await fetch_rows(
            env.db,
            """SELECT d FROM prep_fetches f, jsonb_array_elements(f.searches) s,
                      jsonb_array_elements(s->'dropped') d
               WHERE d->>'reason' LIKE 'recheck:%'""",
        )
        assert log[0]["reason"] == "recheck:age_restricted"
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        shown = [v["url"] for v in pack["role_videos"]] + [
            v["url"] for t in pack["topics"] for v in t["videos"]
        ]
        assert shown and not any(gone in url for url in shown)
        assert await env.worker.run_until_idle() == 0  # nothing due any more

    # The re-checked searches are still reused by the same JD elsewhere: no new search.
    youtube = env.web.count("www.googleapis.com")
    async with signed_in(env.db, "bob@example.com") as bob:
        await ok(await bob.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
        assert await env.worker.run_until_idle() == 1
    assert env.web.count("www.googleapis.com") == youtube


async def test_a_refused_recheck_waits_and_expired_videos_are_deleted(env: Env) -> None:
    env.db.settings.prep_recheck_poll_minutes = 0
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        [(url, title)] = await fetch_rows(
            env.db, "SELECT url, title FROM prep_resources WHERE provider = 'youtube' LIMIT 1"
        )
        await ok(await http.post(f"/api/v1/jobs/{job['id']}/prep/hidden", json={"url": url}))
        await run(env, AGED.format(days=26))

        # YouTube refuses: rows untouched, tried again in prep_recheck_retry_hours.
        env.web.details_status = 403
        assert await env.worker.run_until_idle() == 1
        [(after,)] = await fetch_rows(
            env.db,
            """SELECT round(extract(epoch FROM recheck_after - now()) / 3600)
               FROM prep_fetches WHERE recheck_after IS NOT NULL""",
        )
        assert after == 6
        assert await env.worker.run_until_idle() == 0  # waits, no call
        [refused] = await api_calls(env, "a.trigger = 'recheck'")
        assert refused[7] == "quotaExceeded"

        # Still not renewed at 30 days: deleted; copies of the title are replaced.
        await run(env, AGED.format(days=31))
        await run(env, "UPDATE prep_hidden_items SET created_at = now() - interval '31 days'")
        await env.worker.run_until_idle()
        assert (
            await fetch_rows(env.db, "SELECT 1 FROM prep_resources WHERE provider = 'youtube'")
            == []
        )
        [(hidden_title,)] = await fetch_rows(env.db, "SELECT title FROM prep_hidden_items")
        assert hidden_title == "YouTube video" != title
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
        assert pack["role_videos"] == [] and all(t["videos"] == [] for t in pack["topics"])

    # The expired searches are not reused: the same JD searches YouTube again.
    env.web.details_status = 200
    searches = await api_calls(env, "a.operation = 'search.list'")
    async with signed_in(env.db, "bob@example.com") as bob:
        await ok(await bob.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
        assert await env.worker.run_until_idle() == 1
    assert len(await api_calls(env, "a.operation = 'search.list'")) == len(searches) + 6
