"""What candidates may see: content rules (with an audit trail), the daily YouTube search
budget, the recruiter's approval, hidden items and candidates' reports."""

import uuid
from typing import Any

from httpx import AsyncClient
from sqlalchemy import text

from tests.integration.test_portal_api import anonymous
from tests.integration.test_prep_api import FIXTURES, Env, FakeWeb, ok, ready_job, signed_in
from tests.integration.test_prep_api import env as env


def all_items(pack: dict[str, Any]) -> list[dict[str, Any]]:
    return (
        pack["role_videos"]
        + [i for t in pack["topics"] for i in t["videos"] + t["news"]]
        + [i for t in pack["company_updates"] for i in t["news"]]
    )


async def with_link(env: Env, http: AsyncClient, job: dict[str, Any]) -> str:
    pdf = ("resume_single.pdf", (FIXTURES / "pdfs" / "resume_single.pdf").read_bytes())
    added = await ok(
        await http.post(
            f"/api/v1/jobs/{job['id']}/candidates",
            files=[("resumes", (*pdf, "application/pdf"))],
        ),
        201,
    )
    jc = added["added"][0]["id"]
    invite = await ok(await http.post(f"/api/v1/jobs/{job['id']}/candidates/{jc}/invite"))
    await env.worker.run_until_idle()  # the resume's scoring (an LLM call), out of the way
    return str(invite["token"])


async def test_unsafe_off_topic_and_unverifiable_videos_never_show(env: Env) -> None:
    FakeWeb.bad_videos = True
    try:
        async with signed_in(env.db) as http:
            job = await ready_job(env, http)
            pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
    finally:
        FakeWeb.bad_videos = False
    shown = {i["url"][-10:] for i in all_items(pack)}
    assert not shown & set(FakeWeb.BAD)  # ranked first by YouTube, still none shown
    assert len(pack["role_videos"]) == 6 and all(len(t["videos"]) == 3 for t in pack["topics"])
    # Every drop is recorded with its reason (audit trail).
    async with env.db.sessionmaker() as session:
        rows = (
            await session.execute(
                text(
                    """SELECT d->>'reason', count(*) FROM prep_fetches,
                       jsonb_array_elements(searches) s, jsonb_array_elements(s->'dropped') d
                       WHERE s->>'provider' = 'youtube' GROUP BY 1"""
                )
            )
        ).all()
    reasons = dict(rows)
    # Once per YouTube search (role, 3 skills, HR round, company interview).
    assert reasons == {
        "age_restricted": 6,
        "category_10": 6,
        "blocked_word:sexy": 6,
        "few_views": 6,
        "off_topic": 6,
        "too_short": 6,  # the fake's Short
    }
    # News headlines are checked too: "Fans react ..." never shows (relevance rule).
    assert all("Fans react" not in i["title"] for i in all_items(pack))


async def test_daily_search_budget_stops_before_youtube_refuses(env: Env) -> None:
    env.db.settings.youtube_daily_searches = 2
    async with signed_in(env.db) as http:
        job = await ready_job(env, http)
        pack = await ok(await http.get(f"/api/v1/jobs/{job['id']}/prep"))
    searches = [
        r
        for r in env.web.requests
        if r.url.host == "www.googleapis.com" and r.url.path.endswith("/search")
    ]
    assert len(searches) == 2  # the role + the first skill; the rest never asked
    assert (
        "Today's YouTube search allowance is used up; refresh tomorrow for videos."
        in (pack["notes"])
    )
    assert len(pack["role_videos"]) == 3


async def test_candidates_see_only_what_the_recruiter_approved(env: Env) -> None:
    async with signed_in(env.db) as http, anonymous(env) as candidate:
        job = await ready_job(env, http)
        token = await with_link(env, http, job)
        base = f"/api/v1/jobs/{job['id']}/prep"

        pack = await ok(await http.get(base))
        assert pack["review"] == {
            "required": True,
            "approved_at": None,
            "candidates_see": "nothing",
        }
        view = await ok(await candidate.get(f"/api/v1/portal/{token}"))
        assert view["pack"]["fetched_at"] is None and all_items(view["pack"]) == []

        pack = await ok(await http.post(f"{base}/approve"))
        assert pack["review"]["candidates_see"] == "approved" and pack["review"]["approved_at"]
        approved = {i["url"] for i in all_items(pack)}
        view = await ok(await candidate.get(f"/api/v1/portal/{token}"))
        assert {i["url"] for i in all_items(view["pack"])} == approved

        # A newer gathering isn't shown to candidates until it is approved too.
        async with env.db.sessionmaker() as session:
            await session.execute(
                text("UPDATE prep_fetches SET created_at = created_at - interval '1 day'")
            )
            await session.commit()
        env.web.youtube_status = 403  # (the refresh keeps the old videos; news is new)
        await ok(await http.post(f"{base}/refresh"))
        assert await env.worker.run_until_idle() == 1
        pack = await ok(await http.get(base))
        assert pack["review"]["candidates_see"] == "approved_older"
        view = await ok(await candidate.get(f"/api/v1/portal/{token}"))
        assert {i["url"] for i in all_items(view["pack"])} == approved
        await ok(await http.post(f"{base}/approve"))
        assert (await ok(await http.get(base)))["review"]["candidates_see"] == "approved"

        # Review off: candidates see the newest pack straight away.
        await ok(
            await http.patch(f"/api/v1/jobs/{job['id']}", json={"prep_review_required": False})
        )
        assert (await ok(await http.get(base)))["review"]["candidates_see"] == "latest"


async def test_hidden_items_and_candidate_reports(env: Env) -> None:
    async with signed_in(env.db) as http, anonymous(env) as candidate:
        job = await ready_job(env, http)
        token = await with_link(env, http, job)
        base = f"/api/v1/jobs/{job['id']}/prep"
        pack = await ok(await http.post(f"{base}/approve"))
        video = pack["topics"][0]["videos"][0]
        article = pack["topics"][0]["news"][0]

        # The candidate reports a video; reporting again changes the reason, not the count.
        for reason in ("not_relevant", "misleading"):
            await ok(
                await candidate.post(
                    f"/api/v1/portal/{token}/report",
                    json={"item_id": video["id"], "reason": reason},
                ),
                204,
            )
        bad = await candidate.post(
            f"/api/v1/portal/{token}/report", json={"item_id": str(uuid.uuid4()), "reason": "other"}
        )
        assert bad.status_code == 404
        invalid = await candidate.post(
            f"/api/v1/portal/{token}/report", json={"item_id": video["id"], "reason": "spam"}
        )
        assert invalid.status_code == 422
        # Gone for this candidate from then on (any device), still there for the recruiter.
        view = await ok(await candidate.get(f"/api/v1/portal/{token}"))
        assert video["url"] not in {i["url"] for i in all_items(view["pack"])}
        [report] = (await ok(await http.get(base)))["reports"]
        assert (report["url"], report["count"], report["reasons"], report["hidden"]) == (
            video["url"],
            1,
            ["misleading"],
            False,
        )

        # The recruiter hides it (and an article): gone for every candidate, listed as hidden.
        await ok(await http.post(f"{base}/hidden", json={"url": video["url"]}))
        pack = await ok(await http.post(f"{base}/hidden", json={"url": article["url"]}))
        assert {i["url"] for i in pack["hidden"]} == {video["url"], article["url"]}
        assert not {video["url"], article["url"]} & {i["url"] for i in all_items(pack)}
        assert pack["reports"][0]["hidden"] is True
        view = await ok(await candidate.get(f"/api/v1/portal/{token}"))
        assert not {video["url"], article["url"]} & {i["url"] for i in all_items(view["pack"])}

        # Still hidden after a refresh finds them again; unhide brings it back.
        async with env.db.sessionmaker() as session:
            await session.execute(
                text("UPDATE prep_fetches SET created_at = created_at - interval '1 day'")
            )
            await session.commit()
        await ok(await http.post(f"{base}/refresh"))
        assert await env.worker.run_until_idle() == 1
        pack = await ok(await http.get(base))
        assert video["url"] not in {i["url"] for i in all_items(pack)}
        pack = await ok(await http.delete(f"{base}/hidden", params={"url": video["url"]}))
        assert video["url"] in {i["url"] for i in all_items(pack)}

        # Only this job's items, only the owner.
        missing = await http.post(f"{base}/hidden", json={"url": "https://example.com/other"})
        assert missing.status_code == 404
        async with signed_in(env.db, "bob@example.com") as bob:
            other = await bob.post(f"{base}/hidden", json={"url": article["url"]})
            assert other.status_code == 404
            assert (await bob.post(f"{base}/approve")).status_code == 404
