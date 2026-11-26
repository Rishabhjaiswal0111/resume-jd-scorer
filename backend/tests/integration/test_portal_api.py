"""Candidate prep portal end to end: invite link -> public pack -> activity reports ->
the recruiter's drill-down (job, candidate list, candidate). Real Postgres, fake web."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.main import create_app
from tests.integration.test_prep_api import FIXTURES, Env, ok, ready_job, signed_in
from tests.integration.test_prep_api import env as env

# Nothing about how the candidate was judged, other candidates or the recruiter.
FORBIDDEN_KEYS = {
    "score",
    "verdict",
    "outcome",
    "reasoning",
    "knockout",
    "verify_in_screening",
    "screening",
    "breakdown",
    "summary_reason",
    "run_id",
    "cost",
    "cost_usd",
    "owner_id",
    "email",
    "candidates",
    "resume_text",
    "notes",
    "error_message",
    "next_refresh_at",
}


def keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from keys(v)


def anonymous(env: Env) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=create_app(env.db.settings)), base_url="http://t"
    )


async def application(env: Env, http: AsyncClient) -> tuple[dict[str, Any], str]:
    """A ready job with one candidate (left unscored: the portal doesn't need a score)."""
    job = await ready_job(env, http)
    await ok(await http.post(f"/api/v1/jobs/{job['id']}/prep/approve"))  # review is on
    pdf = ("resume_single.pdf", (FIXTURES / "pdfs" / "resume_single.pdf").read_bytes())
    added = await ok(
        await http.post(
            f"/api/v1/jobs/{job['id']}/candidates", files=[("resumes", (*pdf, "application/pdf"))]
        ),
        201,
    )
    return job, added["added"][0]["id"]


def event(type_: str, *, at: datetime | None = None, **fields: Any) -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "type": type_, "at": (at or datetime.now(UTC)).isoformat()} | {
        k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in fields.items()
    }


def report(visit: str, events: list[dict[str, Any]], sent_at: datetime | None = None) -> Any:
    return {
        "visit_id": visit,
        "sent_at": (sent_at or datetime.now(UTC)).isoformat(),
        "device": "desktop",
        "events": events,
    }


async def test_candidate_activity_reaches_every_drill_down_level(env: Env) -> None:
    async with signed_in(env.db) as http, anonymous(env) as candidate:
        job, jc = await application(env, http)
        base = f"/api/v1/jobs/{job['id']}/candidates/{jc}"

        before = await ok(await http.get(f"{base}/engagement"))
        assert before["invite"] is None and before["summary"]["invited"] is False

        invite = await ok(await http.post(f"{base}/invite"))
        token = invite["token"]
        assert invite["status"] == "active" and len(token) > 30

        # The pack, without anything recruiter-only or about how they were judged.
        view = await ok(await candidate.get(f"/api/v1/portal/{token}"))
        assert view["job_title"] == job["title"] and view["company"] == "Acme Analytics"
        assert not FORBIDDEN_KEYS & set(keys(view)), FORBIDDEN_KEYS & set(keys(view))
        pack = view["pack"]
        video = pack["topics"][0]["videos"][0]  # Python, 540 s
        article = pack["topics"][0]["news"][0]
        role_video = pack["role_videos"][0]

        # Reading the pack (as a link scanner would) records nothing.
        listed = await ok(await http.get(f"/api/v1/jobs/{job['id']}/candidates"))
        assert listed[0]["engagement"]["invited"] is True
        assert listed[0]["engagement"]["opened_at"] is None
        # The token is shown once: later reads carry only the link's state.
        assert (await ok(await http.get(f"{base}/engagement")))["invite"]["token"] is None

        visit = str(uuid.uuid4())
        first = [
            event("open"),
            event("active", seconds=15),
            event("section", section="skill", topic="Python", seconds=20),
            event("video_play", item_id=video["id"]),
            event("video_watch", item_id=video["id"], seconds=30.4, position=270),
            event("video_pause", item_id=video["id"], position=270),
            event("news_open", item_id=article["id"], label=article["title"]),
            event("news_return", item_id=article["id"], seconds=95),
            event("click", label="  Copy\n  link  "),
            # Not this job's: dropped, never named by the page's text.
            event("video_play", item_id=uuid.uuid4(), label="Forged"),
            # A section event must say which section.
            event("section", seconds=10),
        ]
        await ok(
            await candidate.post(f"/api/v1/portal/{token}/events", json=report(visit, first)), 204
        )
        # The browser retried the same report: stored once.
        await ok(
            await candidate.post(f"/api/v1/portal/{token}/events", json=report(visit, first)), 204
        )

        # A second visit from a device whose clock is a year off; inflated numbers.
        visit2 = str(uuid.uuid4())
        wrong_clock = datetime.now(UTC) + timedelta(days=365)
        second = [
            event("open", at=wrong_clock - timedelta(minutes=10)),
            event("active", at=wrong_clock, seconds=5000),
            event("video_play", at=wrong_clock, item_id=role_video["id"]),
            event(
                "video_watch",
                at=wrong_clock,
                item_id=role_video["id"],
                seconds=9000,
                position=99999,
            ),
            event("video_end", at=wrong_clock, item_id=role_video["id"]),
        ]
        await ok(
            await candidate.post(
                f"/api/v1/portal/{token}/events", json=report(visit2, second, sent_at=wrong_clock)
            ),
            204,
        )

        detail = await ok(await http.get(f"{base}/engagement"))
        s = detail["summary"]
        assert s["visits"] == 2 and s["opened_at"] is not None
        # 15 s; the 5000 s report is clamped to the visit's wall-clock length + 60 s.
        assert s["active_seconds"] == 15 + 60
        assert (s["videos_watched"], s["video_seconds"], s["articles_opened"]) == (2, 30 + 120, 1)
        assert detail["sections"] == [{"section": "skill", "topic": "Python", "seconds": 20}]

        by_url = {v["url"]: v for v in detail["videos"]}
        python = by_url[video["url"]]
        assert (python["plays"], python["watched_seconds"], python["furthest_percent"]) == (
            1,
            30,
            50,
        )
        assert python["title"] == video["title"] and python["topic"] == "Python"
        assert python["finished"] is False
        role = by_url[role_video["url"]]
        assert (role["watched_seconds"], role["finished"], role["furthest_percent"]) == (
            120,
            True,
            100,
        )
        [read] = detail["articles"]
        assert (read["opens"], read["away_seconds"], read["url"]) == (1, 95, article["url"])

        # Newest visit first; its time is re-based on the server clock (10 min apart).
        newest, oldest = detail["visits"]
        assert newest["id"] == visit2 and oldest["id"] == visit
        opened = datetime.fromisoformat(newest["events"][0]["at"])
        assert abs((datetime.now(UTC) - opened) - timedelta(minutes=10)) < timedelta(minutes=1)
        # The timeline lists what they did; time reports are rolled up, forged items gone.
        types = [e["type"] for e in oldest["events"]]
        assert types == ["open", "video_play", "video_pause", "news_open", "news_return", "click"]
        assert oldest["events"][-1]["title"] == "Copy link"
        assert "Forged" not in str(detail)

        # Job level.
        summary = await ok(await http.get(f"/api/v1/jobs/{job['id']}/engagement"))
        assert (
            summary["candidates"],
            summary["invited"],
            summary["opened"],
            summary["engaged"],
        ) == (
            1,
            1,
            1,
            1,
        )
        assert summary["active_seconds"] == 75
        assert [r["job_candidate_id"] for r in summary["rows"]] == [jc]
        assert {v["url"] for v in summary["top_videos"]} == {video["url"], role_video["url"]}
        assert summary["top_articles"][0] == {
            "title": article["title"],
            "url": article["url"],
            "kind": "news",
            "topic": "Python",
            "candidates": 1,
            "seconds": 95,
        }

        # Candidate list column.
        [item] = await ok(await http.get(f"/api/v1/jobs/{job['id']}/candidates"))
        assert item["engagement"]["active_seconds"] == 75 and item["engagement"]["visits"] == 2

        # Another account sees none of it and can't make links.
        async with signed_in(env.db, "bob@example.com") as bob:
            assert (await bob.get(f"{base}/engagement")).status_code == 404
            assert (await bob.get(f"/api/v1/jobs/{job['id']}/engagement")).status_code == 404
            assert (await bob.post(f"{base}/invite")).status_code == 404


async def test_links_can_be_replaced_revoked_and_expire(env: Env) -> None:
    async with signed_in(env.db) as http, anonymous(env) as candidate:
        job, jc = await application(env, http)
        base = f"/api/v1/jobs/{job['id']}/candidates/{jc}"
        old = (await ok(await http.post(f"{base}/invite")))["token"]
        new = (await ok(await http.post(f"{base}/invite")))["token"]
        assert old != new
        gone = await candidate.get(f"/api/v1/portal/{old}")
        assert gone.status_code == 404 and "new one" in gone.json()["error"]["message"]
        await ok(await candidate.get(f"/api/v1/portal/{new}"))

        await ok(await http.delete(f"{base}/invite"), 204)
        assert (await candidate.get(f"/api/v1/portal/{new}")).status_code == 404
        visit = report(str(uuid.uuid4()), [event("open")])
        assert (await candidate.post(f"/api/v1/portal/{new}/events", json=visit)).status_code == 404
        assert (await ok(await http.get(f"{base}/engagement")))["invite"]["status"] == "revoked"

        latest = (await ok(await http.post(f"{base}/invite")))["token"]
        async with env.db.sessionmaker() as session:
            await session.execute(
                text("UPDATE prep_invites SET expires_at = now() - interval '1 s'")
            )
            await session.commit()
        assert (await candidate.get(f"/api/v1/portal/{latest}")).status_code == 404
        assert (await ok(await http.get(f"{base}/engagement")))["invite"]["status"] == "expired"
        # Only the hash is stored.
        async with env.db.sessionmaker() as session:
            stored = (await session.execute(text("SELECT token_hash FROM prep_invites"))).scalar()
        assert stored is not None and stored != latest and len(stored) == 64


async def test_portal_link_and_sign_in_are_not_interchangeable(env: Env) -> None:
    async with signed_in(env.db) as http:
        job, jc = await application(env, http)
        token = (await ok(await http.post(f"/api/v1/jobs/{job['id']}/candidates/{jc}/invite")))[
            "token"
        ]
        session_cookie = http.cookies.get(env.db.settings.session_cookie_name)
        assert session_cookie

        async with anonymous(env) as candidate:
            # The link's token is not a sign-in: as a cookie it opens nothing of the recruiter's.
            candidate.cookies.set(env.db.settings.session_cookie_name, token)
            for path in ("/api/v1/auth/me", "/api/v1/jobs", f"/api/v1/jobs/{job['id']}/engagement"):
                assert (await candidate.get(path)).status_code == 401
            # Opening the portal sets no cookie.
            res = await candidate.get(f"/api/v1/portal/{token}")
            assert res.status_code == 200 and "set-cookie" not in res.headers

        async with anonymous(env) as stranger:
            # A recruiter's session token is not a portal link.
            assert (await stranger.get(f"/api/v1/portal/{session_cookie}")).status_code == 404
