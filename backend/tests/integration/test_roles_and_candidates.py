"""Roles end to end (docs/adr/0015), with several candidate accounts at once:

- admin: starts openings gatherings and changes the company list (+ everything a recruiter does)
- recruiter: sees the same, publishes jobs, controls prep before candidates see it (hide /
  block items, switch sections off, show nothing), reads analytics down to one candidate
- candidate: signs up, sees only published jobs, checks their resume against one, opens
  its prep as approved; never reaches a team page or another candidate's data

Real Postgres; fake LLM, fake web and fake careers sites.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.db.models import Organization
from app.main import create_app
from app.services import auth_service, institute_service, program_service
from tests.fakes import claude_message
from tests.integration.test_openings_api import MANUAL, FakeSites, ok
from tests.integration.test_openings_api import sites as sites
from tests.integration.test_portal_api import FORBIDDEN_KEYS, keys
from tests.integration.test_prep_api import JD_TEXT, RUBRIC, Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_workspace_api import EVALUATION

pytestmark = pytest.mark.integration
PDFS = Path(__file__).parents[1] / "fixtures" / "pdfs"
# Candidate-facing match: also nothing about the model, cost or the team's notes.
MATCH_FORBIDDEN = (FORBIDDEN_KEYS - {"score", "verdict", "outcome"}) | {
    "model",
    "engine_version",
    "llm_outcome",
    "weight",
    "earned",
    "run_id",
    "candidate_id",
    "job_candidate_id",
    "owner_id",
}


def client(env: Env) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=create_app(env.db.settings)), base_url="http://t"
    )


INSTITUTE = "Test Institute"


async def institute(env: Env, name: str = INSTITUTE, plan: str = "institute_standard") -> Any:
    """The institute with this name (made on the first call, on `plan`)."""
    async with env.db.sessionmaker() as session:
        found = (
            await session.execute(select(Organization).where(Organization.name == name))
        ).scalar_one_or_none()
        if found is None:
            found = await institute_service.create_institute(
                session, None, name=name, plan_code=plan, seats=100
            )
        return found


@asynccontextmanager
async def team(
    env: Env, email: str, role: str, org: str | None = INSTITUTE
) -> AsyncIterator[AsyncClient]:
    """A team account in the institute `org` (None: the platform's own, outside any)."""
    org_id = (await institute(env, org)).id if org else None
    async with env.db.sessionmaker() as session:
        await auth_service.upsert_user(
            session,
            email=email,
            name=email.split("@")[0].title(),
            password="pw-123",
            role=role,
            organization_id=org_id,
        )
    async with client(env) as http:
        ok(await http.post("/api/v1/auth/login", json={"email": email, "password": "pw-123"}))
        yield http


@asynccontextmanager
async def candidate(env: Env, name: str) -> AsyncIterator[AsyncClient]:
    """A candidate who signed up themself (signed in by the sign-up)."""
    program = f"MBA 2027 · {PROGRAMS.get(name, 'Finance')}"
    org = await institute(env)
    async with env.db.sessionmaker() as session:
        program_id = (await program_service.find_or_create(session, program, org.id)).id
        await session.commit()
    async with client(env) as http:
        email = f"{name.lower()}@students.example.com"
        # The sign-up form lists the team's programmes (no account needed to read it).
        # ...given the institute's code; without it the list is empty.
        assert ok(await http.get("/api/v1/programs")) == []
        listed = ok(await http.get("/api/v1/programs", params={"code": org.invite_code}))
        assert program in {p["name"] for p in listed}
        user = ok(
            await http.post(
                "/api/v1/auth/signup",
                json={
                    "name": f"{name} Kumar",
                    "email": email,
                    "password": "secret-123",
                    "program_id": str(program_id),
                    "invite_code": org.invite_code.lower(),
                },
            ),
            201,
        )
        assert user["role"] == "candidate" and user["email"] == email
        yield http


PROGRAMS = {"Asha": "Marketing", "Bilal": "Operations", "Chen": "Finance"}


async def upload(http: AsyncClient, pdf: str, *, default: bool = False) -> dict[str, Any]:
    data = (PDFS / pdf).read_bytes()
    return ok(  # type: ignore[no-any-return]
        await http.post(
            "/api/v1/me/resumes",
            files={"resume": (pdf, data, "application/pdf")},
            data={"make_default": "true" if default else "false"},
        ),
        201,
    )


def report(events: list[dict[str, Any]]) -> dict[str, Any]:
    now = datetime.now(UTC).isoformat()
    return {
        "visit_id": str(uuid.uuid4()),
        "sent_at": now,
        "device": "phone",
        "events": [{"id": str(uuid.uuid4()), "at": now} | e for e in events],
    }


async def test_candidate_accounts_never_reach_team_pages(env: Env, sites: FakeSites) -> None:
    async with candidate(env, "Asha") as asha, team(env, "rita@example.com", "recruiter") as rita:
        me = ok(await asha.get("/api/v1/auth/me"))
        assert me["role"] == "candidate"
        team_only = [
            ("GET", "/api/v1/jobs"),
            ("GET", "/api/v1/jobs?archived=true"),
            ("POST", "/api/v1/jobs"),
            # Publish and archive are the team's.
            ("PUT", f"/api/v1/openings/{uuid.uuid4()}/publish"),
            ("DELETE", f"/api/v1/openings/{uuid.uuid4()}/publish"),
            ("GET", "/api/v1/candidates"),
            ("GET", "/api/v1/candidates/search?q=python"),
            ("GET", "/api/v1/openings"),
            ("POST", "/api/v1/openings/sync"),
            ("GET", "/api/v1/openings/companies"),
            ("GET", "/api/v1/prep/blocked"),
            ("GET", f"/api/v1/runs/{uuid.uuid4()}"),
            ("GET", f"/api/v1/jobs/{uuid.uuid4()}/engagement"),
        ]
        for method, path in team_only:
            res = await asha.request(method, path)
            assert res.status_code == 403, (method, path, res.text)
            assert res.json()["error"]["code"] == "FORBIDDEN"
        # ...and the team has no candidate pages.
        for path in ("/api/v1/me/jobs", "/api/v1/me/resumes", "/api/v1/me/profile"):
            assert (await rita.get(path)).status_code == 403
        # Signed out: neither.
        async with client(env) as anon:
            assert (await anon.get("/api/v1/me/jobs")).status_code == 401
            assert (await anon.get("/api/v1/jobs")).status_code == 401

        # Sign-up only ever makes candidates, and an email has one account.
        taken = await asha.post(
            "/api/v1/auth/signup",
            json={"name": "Rita", "email": "RITA@example.com", "password": "whatever-1"},
        )
        assert taken.status_code == 409 and taken.json()["error"]["code"] == "EMAIL_TAKEN"
        short = await asha.post(
            "/api/v1/auth/signup", json={"name": "X", "email": "x@y.z", "password": "short"}
        )
        assert short.status_code == 422
    async with env.db.sessionmaker() as session:
        rows = (await session.execute(text("SELECT email, role FROM users"))).all()
    roles: dict[str, str] = {r[0]: r[1] for r in rows}
    assert roles["rita@example.com"] == "recruiter"
    assert roles["asha@students.example.com"] == "candidate"


async def test_only_admins_gather_openings_and_change_companies(env: Env, sites: FakeSites) -> None:
    async with team(env, "rita@example.com", "recruiter") as rita:
        res = await rita.post("/api/v1/openings/sync")
        assert res.status_code == 403
        listing = ok(await rita.get("/api/v1/openings/companies"))  # but sees everything
        assert listing["can_edit"] is False
    async with team(env, "ada@example.com", "admin") as ada:
        assert (await ada.post("/api/v1/openings/sync")).status_code == 202
        assert ok(await ada.get("/api/v1/openings/companies"))["can_edit"] is True


async def test_publish_match_prep_controls_and_analytics_with_many_candidates(
    env: Env, sites: FakeSites
) -> None:
    async with (
        team(env, "rita@example.com", "recruiter") as rita,
        team(env, "ada@example.com", "admin") as ada,
        candidate(env, "Asha") as asha,
        candidate(env, "Bilal") as bilal,
        candidate(env, "Chen") as chen,
    ):
        # Nothing is published yet: candidates see no jobs.
        assert ok(await asha.get("/api/v1/me/jobs")) == {"jobs": [], "has_resume": False}

        # A recruiter publishes one opening; another stays unpublished.
        opening = ok(await rita.post("/api/v1/openings", json=MANUAL), 201)
        hidden = ok(
            await rita.post(
                "/api/v1/openings",
                json={**MANUAL, "title": "Area Sales Manager", "publish": False},
            ),
            201,
        )
        oid = opening["id"]
        for who in (asha, bilal, chen):
            jobs = ok(await who.get("/api/v1/me/jobs"))["jobs"]
            assert [j["id"] for j in jobs] == [oid] and jobs[0]["match"] is None
        assert (await asha.get(f"/api/v1/me/jobs/{hidden['id']}")).status_code == 404
        assert (await asha.post(f"/api/v1/me/jobs/{hidden['id']}/match")).status_code == 404

        # No resume, no match.
        res = await asha.post(f"/api/v1/me/jobs/{oid}/match")
        assert res.status_code == 422 and res.json()["error"]["code"] == "RESUME_MISSING"

        # Two candidates upload and check; the third only looks.
        assert (await upload(asha, "resume_single.pdf"))["filename"] == "resume_single.pdf"
        await upload(bilal, "resume_two_column.pdf")
        env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION), claude_message(EVALUATION))
        first = ok(await asha.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        assert first["match"]["status"] == "queued" and first["prep_available"] is True
        ok(await bilal.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        # Checking again before it's scored doesn't add a second application.
        ok(await asha.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        # parse the JD, gather prep, score both
        assert await env.worker.run_until_idle() == 4

        mine = ok(await asha.get(f"/api/v1/me/jobs/{oid}"))
        match = mine["match_detail"]
        assert match["status"] == "scored" and match["score"] is not None
        assert match["verdict"] and match["requirements"]
        assert match["resume_filename"] == "resume_single.pdf" and match["resume_id"]
        assert {r["outcome"] for r in match["requirements"]} <= {
            "met",
            "partly",
            "missing",
            "unclear",
        }
        assert match["summary"] not in match["strengths"] + match["gaps"]
        leaked = MATCH_FORBIDDEN & set(keys(mine))
        assert not leaked, leaked
        assert ok(await bilal.get(f"/api/v1/me/jobs/{oid}"))["match"]["status"] == "scored"
        assert ok(await chen.get(f"/api/v1/me/jobs/{oid}"))["match"] is None
        assert (await chen.get(f"/api/v1/me/jobs/{oid}/prep")).status_code == 404

        # The recruiter got the job (made from the opening) with both applications.
        rjobs = ok(await rita.get("/api/v1/jobs"))
        assert len(rjobs) == 1 and rjobs[0]["title"]
        jid = rjobs[0]["id"]
        apps = ok(await rita.get(f"/api/v1/jobs/{jid}/candidates"))
        assert sorted(a["source"] for a in apps) == ["applied", "applied"]
        # The team sees who applied: account name, email and programme (not a PDF guess).
        people = {a["candidate"]["name"]: a["candidate"] for a in apps}
        assert set(people) == {"Asha Kumar", "Bilal Kumar"}
        assert people["Asha Kumar"]["email"] == "asha@students.example.com"
        assert people["Asha Kumar"]["program"] == "MBA 2027 · Marketing"
        assert all(a["engagement"]["invited"] for a in apps)
        # Not the admin's job: workspaces stay separate.
        assert (await ada.get(f"/api/v1/jobs/{jid}")).status_code == 404

        # Review is on: candidates see nothing until the recruiter approves.
        view = ok(await asha.get(f"/api/v1/me/jobs/{oid}/prep"))
        assert view["off"] is False and view["pack"]["fetched_at"] is None
        assert not FORBIDDEN_KEYS & set(keys(view))

        pack = ok(await rita.get(f"/api/v1/jobs/{jid}/prep"))
        assert pack["shown"] is True and pack["hidden_sections"] == []
        skill_video = pack["topics"][0]["videos"][0]
        skill_news = pack["topics"][0]["news"][0]
        # Edit before publishing: remove one item for this job, block another for good,
        # switch the role videos off, then approve.
        ok(await rita.post(f"/api/v1/jobs/{jid}/prep/hidden", json={"url": skill_news["url"]}))
        blocked_pack = ok(
            await rita.post(f"/api/v1/jobs/{jid}/prep/blocked", json={"url": skill_video["url"]})
        )
        assert [b["url"] for b in blocked_pack["blocked"]] == [skill_video["url"]]
        assert skill_video["url"] not in {
            v["url"] for t in blocked_pack["topics"] for v in t["videos"]
        }
        ok(await rita.patch(f"/api/v1/jobs/{jid}", json={"prep_hidden_sections": ["role"]}))
        ok(await rita.post(f"/api/v1/jobs/{jid}/prep/approve"))
        recruiter_view = ok(await rita.get(f"/api/v1/jobs/{jid}/prep"))
        assert recruiter_view["hidden_sections"] == ["role"]
        assert recruiter_view["role_videos"]  # the recruiter still sees everything

        for who in (asha, bilal):
            view = ok(await who.get(f"/api/v1/me/jobs/{oid}/prep"))
            p = view["pack"]
            urls = {i["url"] for t in p["topics"] for i in t["videos"] + t["news"]}
            assert p["fetched_at"] and p["topics"] and p["role_videos"] == []
            assert skill_video["url"] not in urls and skill_news["url"] not in urls

        # Blocked for every job and every account: the admin's own job with the same
        # searches doesn't show it either; the admin sees the list and can lift it.
        env.fake.add(claude_message(RUBRIC))
        ajob = ok(await ada.post("/api/v1/jobs", data={"jd_text": JD_TEXT}), 201)
        assert await env.worker.run_until_idle() == 2
        apack = ok(await ada.get(f"/api/v1/jobs/{ajob['id']}/prep"))
        avideos = {v["url"] for t in apack["topics"] for v in t["videos"]}
        assert skill_video["url"] not in avideos
        assert [b["url"] for b in apack["blocked"]] == [skill_video["url"]]
        blocked = ok(await ada.get("/api/v1/prep/blocked"))
        assert len(blocked) == 1 and blocked[0]["blocked_by"] == "Rita"
        assert blocked[0]["job_title"] == rjobs[0]["title"]
        assert (
            await ada.delete("/api/v1/prep/blocked", params={"url": skill_video["url"]})
        ).status_code == 204
        apack = ok(await ada.get(f"/api/v1/jobs/{ajob['id']}/prep"))
        assert skill_video["url"] in {v["url"] for t in apack["topics"] for v in t["videos"]}
        assert ok(await rita.get("/api/v1/prep/blocked")) == []

        # Activity from two candidates reaches the recruiter's analytics and drill-down.
        p = ok(await asha.get(f"/api/v1/me/jobs/{oid}/prep"))["pack"]
        video, article = p["topics"][0]["videos"][0], p["topics"][0]["news"][0]
        await asha.post(
            f"/api/v1/me/jobs/{oid}/prep/events",
            json=report(
                [
                    {"type": "open"},
                    {"type": "active", "seconds": 40},
                    {"type": "section", "section": "skill", "topic": "Python", "seconds": 30},
                    {"type": "video_play", "item_id": video["id"]},
                    {"type": "video_watch", "item_id": video["id"], "seconds": 25, "position": 60},
                    {"type": "news_open", "item_id": article["id"]},
                ]
            ),
        )
        await bilal.post(
            f"/api/v1/me/jobs/{oid}/prep/events",
            json=report([{"type": "open"}, {"type": "active", "seconds": 5}]),
        )
        # Asha reports an article: gone for her, listed for the recruiter.
        ok(
            await asha.post(
                f"/api/v1/me/jobs/{oid}/prep/report",
                json={"item_id": article["id"], "reason": "not_relevant"},
            ),
            204,
        )
        after = ok(await asha.get(f"/api/v1/me/jobs/{oid}/prep"))["pack"]
        assert article["url"] not in {n["url"] for t in after["topics"] for n in t["news"]}
        assert article["url"] in {
            n["url"]
            for t in ok(await bilal.get(f"/api/v1/me/jobs/{oid}/prep"))["pack"]["topics"]
            for n in t["news"]
        }

        stats = ok(await rita.get(f"/api/v1/jobs/{jid}/engagement"))
        assert (stats["candidates"], stats["invited"], stats["opened"], stats["engaged"]) == (
            2,
            2,
            2,
            1,
        )
        assert stats["top_videos"][0]["url"] == video["url"]
        rows = {r["name"]: r for r in stats["rows"]}
        assert rows["Asha Kumar"]["email"] == "asha@students.example.com"
        assert rows["Bilal Kumar"]["program"] == "MBA 2027 · Operations"
        assert stats["rows"][0]["engagement"]["videos_watched"] == 1
        asha_app = stats["rows"][0]["job_candidate_id"]
        drill = ok(await rita.get(f"/api/v1/jobs/{jid}/candidates/{asha_app}/engagement"))
        assert drill["summary"]["videos_watched"] == 1 and drill["summary"]["articles_opened"] == 1
        assert drill["visits"][0]["device"] == "phone"
        assert drill["videos"][0]["url"] == video["url"]
        reports = ok(await rita.get(f"/api/v1/jobs/{jid}/prep"))["reports"]
        assert [r["url"] for r in reports] == [article["url"]]

        # The recruiter turns prep off entirely: candidates see nothing.
        ok(await rita.patch(f"/api/v1/jobs/{jid}", json={"prep_shown": False}))
        off = ok(await asha.get(f"/api/v1/me/jobs/{oid}/prep"))
        assert off["off"] is True
        assert off["pack"]["topics"] == [] and off["pack"]["company_profile"] is None
        assert ok(await asha.get(f"/api/v1/me/jobs/{oid}"))["prep_available"] is False
        ok(await rita.patch(f"/api/v1/jobs/{jid}", json={"prep_shown": True}))

        # Revoking one candidate's prep closes it for them only.
        revoke = await rita.delete(f"/api/v1/jobs/{jid}/candidates/{asha_app}/invite")
        assert revoke.status_code == 204
        assert (await asha.get(f"/api/v1/me/jobs/{oid}/prep")).status_code == 404
        assert ok(await asha.get(f"/api/v1/me/jobs/{oid}"))["prep_available"] is False
        assert (await bilal.get(f"/api/v1/me/jobs/{oid}/prep")).status_code == 200

        # A resume just for this job: the default stays, the same application is re-scored.
        tailored = await upload(bilal, "resume_multipage.pdf")
        assert tailored["is_default"] is False
        library = ok(await bilal.get("/api/v1/me/resumes"))
        assert [(r["filename"], r["is_default"], r["jobs"]) for r in library] == [
            ("resume_two_column.pdf", True, 1),
            ("resume_multipage.pdf", False, 0),
        ]
        env.fake.add(claude_message(EVALUATION))
        again = ok(
            await bilal.post(f"/api/v1/me/jobs/{oid}/match", json={"resume_id": tailored["id"]}),
            202,
        )
        assert again["match"]["status"] == "queued"
        assert await env.worker.run_until_idle() == 1
        fresh = ok(await bilal.get(f"/api/v1/me/jobs/{oid}"))["match_detail"]
        assert fresh["status"] == "scored" and fresh["resume_id"] == tailored["id"]
        assert fresh["resume_filename"] == "resume_multipage.pdf"
        assert len(ok(await rita.get(f"/api/v1/jobs/{jid}/candidates"))) == 2
        # Someone else's resume can't be used.
        other = ok(await asha.get("/api/v1/me/resumes"))[0]["id"]
        res = await bilal.post(f"/api/v1/me/jobs/{oid}/match", json={"resume_id": other})
        assert res.status_code == 404
        # Making it the default.
        made = ok(await bilal.post(f"/api/v1/me/resumes/{tailored['id']}/default"))
        assert made[0]["filename"] == "resume_multipage.pdf" and made[0]["is_default"]

        # Unpublished: gone from every candidate's list.
        assert (await rita.delete(f"/api/v1/openings/{oid}/publish")).status_code == 204
        for who in (asha, bilal, chen):
            assert ok(await who.get("/api/v1/me/jobs"))["jobs"] == []
        assert (await asha.get(f"/api/v1/me/jobs/{oid}")).status_code == 404


async def test_identical_resume_file_never_joins_another_account(
    env: Env, sites: FakeSites
) -> None:
    """Resumes are stored once per file: a byte-identical PDF from a second account must not
    land on the first account's application (or show up in its list)."""
    async with (
        team(env, "rita@example.com", "recruiter") as rita,
        candidate(env, "Asha") as asha,
        candidate(env, "Bilal") as bilal,
    ):
        oid = ok(await rita.post("/api/v1/openings", json=MANUAL), 201)["id"]
        await upload(asha, "resume_single.pdf")
        await upload(bilal, "resume_single.pdf")
        env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
        ok(await asha.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        await env.worker.run_until_idle()

        res = await bilal.post(f"/api/v1/me/jobs/{oid}/match")
        assert res.status_code == 409 and res.json()["error"]["code"] == "RESUME_IN_USE"
        assert ok(await bilal.get(f"/api/v1/me/jobs/{oid}"))["match"] is None
        jid = ok(await rita.get("/api/v1/jobs"))[0]["id"]
        [only] = ok(await rita.get(f"/api/v1/jobs/{jid}/candidates"))
        assert only["candidate"]["name"] == "Asha Kumar"
        # Their own copy works.
        own = await upload(bilal, "resume_two_column.pdf", default=True)
        env.fake.add(claude_message(EVALUATION))
        ok(await bilal.post(f"/api/v1/me/jobs/{oid}/match", json={"resume_id": own["id"]}), 202)
        await env.worker.run_until_idle()
        assert ok(await bilal.get(f"/api/v1/me/jobs/{oid}"))["match"]["status"] == "scored"
