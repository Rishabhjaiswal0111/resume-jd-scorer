"""Institutes, plans and limits end to end (docs/adr/0018,
docs/plan-plans-limits-admin-console.md §12-13). Real Postgres; fake model and web.

Each test names the use case (U…) from the plan it checks.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text, update

from app.billing import service as billing
from app.billing import upkeep
from app.core.errors import LimitReachedError
from app.db.models import (
    Opening,
    OpeningCompany,
    Organization,
    OutboundEmail,
    PracticeAnswer,
    StudentSearch,
    Subscription,
    UsageEvent,
    User,
)
from app.openings import skills
from app.schemas.engagement import PortalPack, PortalView
from app.schemas.practice import PracticeQuestion, PracticeUpdate, PracticeView
from app.services import plan_view_service, student_service
from tests.fakes import claude_message
from tests.integration.test_openings_api import MANUAL, FakeSites, ok
from tests.integration.test_openings_api import sites as sites
from tests.integration.test_prep_api import JD_TEXT, RUBRIC, Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import client, institute, team, upload
from tests.integration.test_workspace_api import EVALUATION

pytestmark = pytest.mark.integration
FIXTURES = Path(__file__).parents[1] / "fixtures"
_ = PracticeAnswer  # (imported for readers: practice ticks live there)


def jd(n: int) -> str:
    """A different pasted JD each time (a new document, so a new read)."""
    return f"{JD_TEXT}\n\nReference AB-{n:03d}: this team ships every week."


def meter(plan: dict[str, Any], name: str) -> dict[str, Any]:
    return next(m for m in plan["meters"] if m["meter"] == name)


def error(res: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert res.status_code == status, res.text
    body = res.json()["error"]
    assert body["code"] == code, body
    return body  # type: ignore[no-any-return]


@asynccontextmanager
async def student(
    env: Env, name: str, *, code: str | None = None, **extra: Any
) -> AsyncIterator[AsyncClient]:
    """A student who signed up themself (on their own unless `code` names an institute)."""
    async with client(env) as http:
        body = {
            "name": f"{name} Rao",
            "email": f"{name.lower()}@mail.example.com",
            "password": "secret-123",
            "invite_code": code,
            **extra,
        }
        ok(await http.post("/api/v1/auth/signup", json=body), 201)
        yield http


async def ledger(env: Env, email: str | None = None) -> list[tuple[str, str]]:
    """(meter, state) of every usage event, oldest first (optionally one account's)."""
    async with env.db.sessionmaker() as session:
        stmt = select(UsageEvent.meter, UsageEvent.state).order_by(UsageEvent.created_at)
        if email:
            stmt = stmt.join(User, User.id == UsageEvent.user_id).where(User.email == email)
        return [(m, s) for m, s in (await session.execute(stmt)).all()]


async def set_sub(
    env: Env, *, org: str | None = None, email: str | None = None, **values: Any
) -> None:
    async with env.db.sessionmaker() as session:
        if org:
            org_id = (
                await session.execute(select(Organization.id).where(Organization.name == org))
            ).scalar_one()
            holder = Subscription.organization_id == org_id
        else:
            user_id = (
                await session.execute(select(User.id).where(User.email == email))
            ).scalar_one()
            holder = Subscription.user_id == user_id
        await session.execute(
            update(Subscription).where(holder, Subscription.is_current.is_(True)).values(**values)
        )
        await session.commit()


# ---------------------------------------------------------------------- students


async def test_u1_email_code_starts_the_trial(env: Env) -> None:
    env.db.settings.email_verification_required = True
    async with client(env) as http:
        body = {"name": "Ira Sen", "email": "ira@mail.example.com", "password": "secret-123"}
        view = ok(await http.post("/api/v1/auth/signup", json=body), 201)
        assert view["email_verified"] is False and view["dev_code"]
        # Free until confirmed; counted actions wait for the code.
        assert ok(await http.get("/api/v1/me/plan"))["plan"] == "Free"
        res = await http.post("/api/v1/me/tracked", json={"description": jd(1)})
        error(res, 403, "EMAIL_NOT_VERIFIED")
        # A new code at most once a minute.
        error(await http.post("/api/v1/auth/verify/send"), 429, "CODE_TOO_SOON")
        wrong = "000000" if view["dev_code"] != "000000" else "111111"
        error(
            await http.post("/api/v1/auth/verify", json={"code": wrong}), 422, "VALIDATION_FAILED"
        )
        me = ok(await http.post("/api/v1/auth/verify", json={"code": view["dev_code"]}))
        assert me["email_verified"] is True
        plan = ok(await http.get("/api/v1/me/plan"))
        assert plan["plan"] == "Trial" and plan["trial_ends_at"]
        assert meter(plan, "job_added")["limit"] == 5 and plan["referral_code"]
    async with env.db.sessionmaker() as session:
        sent = (await session.execute(select(OutboundEmail))).scalars().one()
    # The code never stays in the stored copy.
    assert sent.template == "verify_code" and view["dev_code"] not in sent.body + sent.subject


async def test_u3_u4_u5_jobs_added_rechecks_and_the_ledger(env: Env) -> None:
    async with student(env, "Meera") as meera:
        await upload(meera, "resume_single.pdf")
        job_ids = []
        for n in range(5):
            env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
            added = ok(
                await meera.post(
                    "/api/v1/me/tracked",
                    json={"title": f"Analyst {n}", "company": "Acme", "description": jd(n)},
                ),
                202,
            )
            job_ids.append(added["job_id"])
        await env.worker.run_until_idle()
        jobs = ok(await meera.get("/api/v1/me/tracked"))["jobs"]
        assert len(jobs) == 5 and {j["match"]["status"] for j in jobs} == {"scored"}
        assert {j["tracker_status"] for j in jobs} == {"saved"}
        assert all(j["readiness"]["matched"] for j in jobs)
        assert await ledger(env) == [("job_added", "charged")] * 5

        # U3: the 6th is refused, with what the screen needs to say so.
        res = await meera.post("/api/v1/me/tracked", json={"description": jd(5)})
        body = error(res, 402, "LIMIT_REACHED")
        assert body["details"]["meter"] == "job_added"
        assert (body["details"]["used"], body["details"]["limit"]) == (5, 5)
        # U4: the same job again with the same resume counts nothing (and isn't refused).
        same = {"title": "Analyst 0", "company": "Acme", "description": jd(0)}
        ok(await meera.post("/api/v1/me/tracked", json=same), 202)
        assert len(await ledger(env)) == 5

        # U5: another resume on the same job is a re-check: at most 3 per job.
        first = job_ids[0]
        for pdf in ("resume_two_column.pdf", "resume_multipage.pdf", "jd_backend.pdf"):
            await upload(meera, pdf, default=True)
            env.fake.add(claude_message(EVALUATION))
            ok(await meera.post(f"/api/v1/me/tracked/{first}/recheck"), 202)
            await env.worker.run_until_idle()
        assert [m for m, _ in await ledger(env)].count("recheck") == 3
        await upload(meera, "resume_single.pdf", default=True)  # replaces the oldest (limit 3)
        res = await meera.post(f"/api/v1/me/tracked/{first}/recheck")
        # Back to the first resume is a new score (a model call): the 4th re-check is refused.
        body = error(res, 402, "LIMIT_REACHED")
        assert body["details"]["scope"] == "job" and body["details"]["limit"] == 3
        library = ok(await meera.get("/api/v1/me/resumes"))
        assert len(library) == 3  # the trial keeps 3 resumes

        # Tracker and removal.
        moved = ok(
            await meera.put(f"/api/v1/me/tracked/{first}/tracker", json={"status": "applied"})
        )
        assert moved["tracker_status"] == "applied"
        assert (await meera.delete(f"/api/v1/me/tracked/{job_ids[4]}")).status_code == 204
        assert len(ok(await meera.get("/api/v1/me/tracked"))["jobs"]) == 4
        # Removing a job doesn't give its count back.
        plan = ok(await meera.get("/api/v1/me/plan"))
        assert meter(plan, "job_added")["used"] == 5


async def test_u7_a_failed_score_is_refunded_and_a_retry_counts_again(env: Env) -> None:
    async with student(env, "Tara") as tara:
        await upload(tara, "resume_single.pdf")
        rejected = httpx2.Response(
            400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "x"}}
        )
        env.fake.add(claude_message(RUBRIC), rejected)
        job = ok(await tara.post("/api/v1/me/tracked", json={"description": jd(1)}), 202)
        await env.worker.run_until_idle()
        assert ok(await tara.get(f"/api/v1/me/tracked/{job['job_id']}"))["match"]["status"] == (
            "failed"
        )
        assert await ledger(env) == [("job_added", "refunded")]
        assert meter(ok(await tara.get("/api/v1/me/plan")), "job_added")["used"] == 0

        env.fake.add(claude_message(EVALUATION))
        ok(await tara.post(f"/api/v1/me/tracked/{job['job_id']}/recheck"), 202)
        assert await ledger(env) == [("job_added", "held")]
        await env.worker.run_until_idle()
        assert await ledger(env) == [("job_added", "charged")]


async def test_u6_two_requests_for_the_last_unit_get_exactly_one(env: Env) -> None:
    async with student(env, "Kabir"):
        pass
    async with env.db.sessionmaker() as session:
        user = (
            (await session.execute(select(User).where(User.email == "kabir@mail.example.com")))
            .unique()
            .scalar_one()
        )
        sub = await billing.subscription_for(session, user)
        assert sub is not None
        for n in range(4):  # the trial allows 5
            await billing.hold(session, sub, meter="job_added", ref=f"job:{n}", user_id=user.id)
        await session.commit()
        sub_id, user_id = sub.id, user.id

    async def take(ref: str) -> str:
        async with env.db.sessionmaker() as session:
            sub = await session.get(Subscription, sub_id)
            try:
                await billing.hold(session, sub, meter="job_added", ref=ref, user_id=user_id)
                await asyncio.sleep(0.05)  # hold the row lock a little
                await session.commit()
                return "ok"
            except LimitReachedError:
                await session.rollback()
                return "refused"

    results = await asyncio.gather(take("job:a"), take("job:b"))
    assert sorted(results) == ["ok", "refused"]


async def test_free_plan_shows_less_of_prep_and_practice(env: Env) -> None:
    async with student(env, "Neel"):
        pass
    async with env.db.sessionmaker() as session:
        user = (
            (await session.execute(select(User).where(User.email == "neel@mail.example.com")))
            .unique()
            .scalar_one()
        )
        await billing.start_subscription(
            session, await billing.plan_by_code(session, "student_free"), user_id=user.id
        )
        await session.commit()
        questions = [
            PracticeQuestion(
                key=f"q{n}",
                question=f"Question {n}",
                good_answer=[],
                requirement=None,
                focus="prepare",
                found=None,
                practised=False,
                notes=None,
            )
            for n in range(6)
        ]
        view = PracticeView(status="ready", questions=questions, practised=0, total=6)
        cut = await plan_view_service.cut_practice(session, user, view)
        assert [q.key for q in cut.questions] == ["q0", "q1", "q2"]
        assert cut.locked == 3 and cut.notes_allowed is False
        # Ticks on the shown questions are fine; notes and hidden questions aren't.
        await plan_view_service.check_practice_write(
            session, user, view, "q0", PracticeUpdate(practised=True)
        )
        for key, body in (
            ("q4", PracticeUpdate(practised=True)),
            ("q0", PracticeUpdate(notes="x")),
        ):
            with pytest.raises(Exception, match="Standard"):
                await plan_view_service.check_practice_write(session, user, view, key, body)
        pack = PortalPack.model_construct(
            fetched_at=None,
            company=None,
            company_profile=None,
            company_updates=[],
            role_videos=[object()],  # type: ignore[list-item]
            topics=[object()],  # type: ignore[list-item]
        )
        portal = PortalView.model_construct(
            job_title="x", company=None, first_name=None, off=False, pack=pack, locked=[]
        )
        cut_portal = await plan_view_service.cut_portal(session, user, portal)
        assert cut_portal.locked == ["videos"]
        assert cut_portal.pack.role_videos == [] and cut_portal.pack.topics == []


async def test_free_feed_follows_delay_and_closing_soon(env: Env) -> None:
    now = datetime.now(UTC)
    async with env.db.sessionmaker() as session:
        for n in range(12):
            session.add(
                OpeningCompany(key=f"co{n}", name=f"Company {n}", sector="IT", source="greenhouse")
            )
        await session.commit()

        def opening(
            key: str,
            title: str,
            *,
            found_h: float,
            closes_h: float | None = None,
            feed: bool = False,
        ) -> Opening:
            return Opening(
                company_key=key,
                company=key,
                sector="IT",
                source="jsearch" if feed else "greenhouse",
                external_id=uuid.uuid4().hex,
                title=title,
                url="https://x.example.com",
                posted_at=now - timedelta(hours=found_h),
                first_seen_at=now - timedelta(hours=found_h),
                last_seen_at=now,
                closes_at=now + timedelta(hours=closes_h) if closes_h else None,
                role_family="other",
                tracks=["mba"],
                seniority="entry",
                feed_key="global-search" if feed else None,
            )

        session.add_all(
            [
                opening("co0", "Found 23 h ago", found_h=23),
                opening("co0", "Found 25 h ago", found_h=25),
                opening("co0", "Closes tomorrow", found_h=1, closes_h=24),
                opening("co5", "Not followed", found_h=48),
                opening("hirer", "Open Search, 30 h", found_h=30, feed=True),
            ]
        )
        await session.commit()
    async with student(env, "Ravi") as ravi:
        await set_sub(
            env,
            email="ravi@mail.example.com",
            plan_id=(await _plan_id(env, "student_free")),
        )
        follows = ok(await ravi.get("/api/v1/me/follows"))
        assert follows["limit"] == 10
        assert follows["companies"][0]["key"] == "co0"  # most fresher jobs this week first
        res = await ravi.put(
            "/api/v1/me/follows", json={"company_keys": [f"co{n}" for n in range(11)]}
        )
        error(res, 402, "LIMIT_REACHED")
        ok(await ravi.put("/api/v1/me/follows", json={"company_keys": ["co0", "co1"]}))
        # Changed once this week: the next change waits (Free).
        error(
            await ravi.put("/api/v1/me/follows", json={"company_keys": ["co2"]}),
            402,
            "LIMIT_REACHED",
        )
        feed = ok(await ravi.get("/api/v1/me/feed"))
        assert feed["delayed_hours"] == 24 and feed["all_companies"] is False
        assert {o["title"] for o in feed["openings"]} == {
            "Found 25 h ago",
            "Closes tomorrow",
            "Open Search, 30 h",
        }
        assert next(o for o in feed["openings"] if o["title"] == "Open Search, 30 h")[
            "from_open_search"
        ]
    async with student(env, "Pia") as pia:  # the trial: every company, at once
        feed = ok(await pia.get("/api/v1/me/feed"))
        assert feed["delayed_hours"] == 0 and len(feed["openings"]) == 5


async def _plan_id(env: Env, code: str) -> Any:
    async with env.db.sessionmaker() as session:
        plan = await billing.plan_by_code(session, code)
        await session.commit()
        return plan.id


async def test_student_open_search_cache_limit_and_pool(env: Env) -> None:
    settings = env.db.settings
    settings.jsearch_api_key = __import__("pydantic").SecretStr("js-test")
    settings.student_search_monthly_credits = 2
    settings.openings_max_age_days = 900  # the recorded answer is from Dec 3
    answer = json.loads((FIXTURES / "jsearch" / "search_fresher_india.json").read_text())
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.params.get("query", ""))
        return httpx.Response(200, json=answer, headers={"x-rapidapi-billing": "1"})

    async with student(env, "Asmi"):
        pass
    async with env.db.sessionmaker() as session:
        user = (
            (await session.execute(select(User).where(User.email == "asmi@mail.example.com")))
            .unique()
            .scalar_one()
        )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:

        async def search(q: str) -> Any:
            async with env.db.sessionmaker() as session:
                return await student_service.open_search(
                    session, env.db.sessionmaker, env.db.storage, settings, user, q, http=http
                )

        first = await search("Management  Trainee")
        assert first.query == "management trainee" and first.credits == 1 and not first.cached
        assert first.openings and all(o.from_open_search for o in first.openings)
        again = await search("management trainee")
        assert again.cached and again.credits == 0 and len(calls) == 1
        await search("graduate engineer trainee")
        # The students' pool (2 credits) is used: a new search can't run, and isn't counted.
        with pytest.raises(student_service.OpenSearchUnavailableError):
            await search("entry level analyst")
    async with env.db.sessionmaker() as session:
        states = [
            s
            for _, s in (
                await session.execute(
                    select(UsageEvent.meter, UsageEvent.state)
                    .where(UsageEvent.meter == "open_search")
                    .order_by(UsageEvent.created_at)
                )
            ).all()
        ]
        assert states == ["charged", "charged", "refunded"]
        searches = list((await session.execute(select(StudentSearch))).scalars())
        assert [s.cached for s in searches].count(True) == 1
        pool = (
            await session.execute(
                text("SELECT sum(credits) FROM jsearch_calls WHERE feed_key = 'students'")
            )
        ).scalar_one()
        assert pool == 2


# ---------------------------------------------------------------------- institutes


async def test_u9_u12_u13_institute_seats_cap_and_read_only(env: Env, sites: FakeSites) -> None:
    org = await institute(env, "Small College", plan="institute_trial")
    await set_sub(
        env, org="Small College", overrides={"limits": {"seats": {"value": 2, "until": None}}}
    )
    async with team(env, "head@small.example.com", "org_admin", org="Small College") as head:  # noqa: SIM117
        async with (
            student(env, "Uma", code=org.invite_code) as uma,
            student(env, "Vik", code=org.invite_code),
        ):
            res = await client(env).__aenter__()
            body = {
                "name": "W",
                "email": "w@mail.example.com",
                "password": "secret-123",
                "invite_code": org.invite_code,
            }
            error(await res.post("/api/v1/auth/signup", json=body), 402, "LIMIT_REACHED")
            await res.aclose()

            overview = ok(await head.get("/api/v1/institute"))
            assert overview["seats_used"] == 2 and overview["seats"] == 2
            assert overview["invite_code"] == org.invite_code
            # The cap is ours to set (the ops team, in the console), not the institute's.
            res = await head.put("/api/v1/institute/student-cap", json={"per_student_cap": 1})
            assert res.status_code in (404, 405)
            async with team(env, "root@platform.example.com", "admin", org=None) as root:
                url = f"/api/v1/admin/clients/institute/{org.id}/actions"
                error(
                    await root.post(
                        url, json={"action": "set_student_cap", "cap": 0, "reason": "x1"}
                    ),
                    422,
                    "VALIDATION_FAILED",
                )
                capped = ok(
                    await root.post(
                        url,
                        json={"action": "set_student_cap", "cap": 1, "reason": "Cell asked for 1"},
                    )
                )
                assert capped["per_student_cap"] == 1
                assert capped["history"][0]["action"] == "client.set_student_cap"
                assert capped["history"][0]["after"]["per_student_cap"] == 1
            assert ok(await head.get("/api/v1/institute"))["per_student_cap"] == 1

            env.fake.add(claude_message(RUBRIC), claude_message(RUBRIC))
            opening = ok(await head.post("/api/v1/openings", json=MANUAL), 201)
            second = ok(
                await head.post("/api/v1/openings", json={**MANUAL, "title": "Second job"}), 201
            )
            await env.worker.run_until_idle()  # both JDs are read when published
            await upload(uma, "resume_single.pdf")
            env.fake.add(claude_message(EVALUATION))
            ok(await uma.post(f"/api/v1/me/jobs/{opening['id']}/match"), 202)
            await env.worker.run_until_idle()
            scored = ok(await uma.get(f"/api/v1/me/jobs/{opening['id']}"))
            assert scored["match"]["status"] == "scored"
            res2 = await uma.post(f"/api/v1/me/jobs/{second['id']}/match")
            body2 = error(res2, 402, "LIMIT_REACHED")
            assert body2["details"]["scope"] == "student"
            # Institute students don't get the feed or their own jobs.
            error(await uma.get("/api/v1/me/feed"), 403, "FEATURE_NOT_IN_PLAN")
            plan = ok(await uma.get("/api/v1/me/plan"))
            assert plan["institute"] == "Small College"
            assert meter(plan, "match_check")["mine"] == 1

            # U13: the trial ends: reads work, changes don't, nothing is deleted.
            await set_sub(
                env, org="Small College", trial_ends_at=datetime.now(UTC) - timedelta(minutes=1)
            )
            assert (await head.get("/api/v1/institute")).status_code == 200
            assert (await head.get("/api/v1/jobs")).status_code == 200
            error(
                await head.post("/api/v1/openings", json={**MANUAL, "title": "Third"}),
                402,
                "PLAN_INACTIVE",
            )
            error(await uma.post(f"/api/v1/me/jobs/{opening['id']}/match"), 402, "PLAN_INACTIVE")
            assert (await uma.get(f"/api/v1/me/jobs/{opening['id']}")).status_code == 200


ISOLATED_PARAMS = (
    "{job_id}",
    "{job_candidate_id}",
    "{candidate_id}",
    "{run_id}",
    "{user_id}",
    "{program_id}",
)
# Paths without an institute's ids: shared by design (the openings catalogue, auth, public
# links) or reading only the caller's own institute.
SHARED = {
    "/api/v1/analytics",
    "/api/v1/auth/demo",
    "/api/v1/auth/demo-login/{key}",  # the 4 demo logins (not prod): no institute data
    "/api/v1/auth/demo-logins",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/auth/me",
    "/api/v1/auth/signup",
    "/api/v1/auth/verify",
    "/api/v1/auth/verify/send",
    "/api/v1/board/{token}",
    "/api/v1/board/{token}/openings/{opening_id}",
    "/api/v1/candidates",
    "/api/v1/candidates/search",
    "/api/v1/healthz",
    "/api/v1/readyz",
    "/api/v1/institute",
    "/api/v1/institute/code",
    "/api/v1/institute/plan",
    "/api/v1/institute/staff",
    "/api/v1/institute/student-cap",
    "/api/v1/jobs",
    "/api/v1/openings",
    "/api/v1/openings/board",
    "/api/v1/openings/companies",
    "/api/v1/openings/companies/detect",
    "/api/v1/openings/companies/test",
    "/api/v1/openings/companies/{key}",
    "/api/v1/openings/companies/{key}/check",
    "/api/v1/openings/global-search",
    "/api/v1/openings/global-search/check",
    "/api/v1/openings/global-search/test",
    "/api/v1/openings/sync",
    "/api/v1/openings/{opening_id}",
    "/api/v1/openings/{opening_id}/close",
    "/api/v1/openings/{opening_id}/publish",
    "/api/v1/openings/{opening_id}/reopen",
    "/api/v1/portal/{token}",
    "/api/v1/portal/{token}/events",
    "/api/v1/portal/{token}/report",
    "/api/v1/prep/blocked",
    "/api/v1/programs",
    "/api/v1/programs/institute",
}


async def test_u10_another_institute_never_reaches_your_data(env: Env, sites: FakeSites) -> None:
    """Every team route that takes an institute's ids answers 403/404 (never 2xx) to
    another institute. A new route must be classified here, or this test fails."""
    a = await institute(env, "Institute A")
    await institute(env, "Institute B")
    async with (
        team(env, "ann@a.example.com", "recruiter", org="Institute A") as ann,
        team(env, "ben@b.example.com", "recruiter", org="Institute B") as ben,
    ):
        program = ok(await ann.post("/api/v1/programs", json={"name": "MBA 2027"}), 201)
        async with student(env, "Ama", code=a.invite_code, program_id=program["id"]) as ama:
            opening = ok(await ann.post("/api/v1/openings", json=MANUAL), 201)
            await upload(ama, "resume_single.pdf")
            env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
            ok(await ama.post(f"/api/v1/me/jobs/{opening['id']}/match"), 202)
            await env.worker.run_until_idle()
            # B's students don't see A's published job.
            async with student(
                env, "Bo", code=(await institute(env, "Institute B")).invite_code
            ) as bo:
                assert ok(await bo.get("/api/v1/me/jobs"))["jobs"] == []
                error(await bo.get(f"/api/v1/me/jobs/{opening['id']}"), 404, "NOT_FOUND")

        jobs = ok(await ann.get("/api/v1/jobs"))
        job_id = (jobs["items"] if isinstance(jobs, dict) else jobs)[0]["id"]
        jcs = ok(await ann.get(f"/api/v1/jobs/{job_id}/candidates"))
        jc = (jcs["items"] if isinstance(jcs, dict) else jcs)[0]
        async with env.db.sessionmaker() as session:
            ids = {
                "{job_id}": job_id,
                "{job_candidate_id}": jc["id"],
                "{candidate_id}": jc.get("candidate_id") or jc["candidate"]["id"],
                "{run_id}": jc.get("run_id") or str(uuid.uuid4()),
                "{user_id}": str(
                    (
                        await session.execute(
                            select(User.id).where(User.email == "ama@mail.example.com")
                        )
                    ).scalar_one()
                ),
                "{program_id}": program["id"],
            }
        # A's own view works (the ids are real)...
        assert (await ann.get(f"/api/v1/analytics/jobs/{job_id}")).status_code == 200
        assert (
            await ann.get(f"/api/v1/analytics/candidates/{ids['{user_id}']}")
        ).status_code == 200

        paths = env_paths(env)
        unclassified = [
            p
            for p in paths
            if p not in SHARED
            and not any(x in p for x in ISOLATED_PARAMS)
            and not p.startswith(("/api/v1/me", "/api/v1/admin"))
        ]
        assert unclassified == [], f"classify these routes in SHARED or by id: {unclassified}"
        leaks = []
        for path, methods in paths.items():
            if not any(x in path for x in ISOLATED_PARAMS) or path.startswith("/api/v1/me"):
                continue
            url = path
            for param, value in ids.items():
                url = url.replace(param, str(value))
            for method in methods:
                res = await ben.request(method.upper(), url, json={} if method != "get" else None)
                if res.status_code < 300:
                    leaks.append((method, path, res.status_code))
        assert leaks == []
        # ...and B's overview shows none of A.
        overview = ok(await ben.get("/api/v1/analytics"))
        assert overview["jobs"] == []
        assert {c["email"] for c in overview["candidates"]} == {"bo@mail.example.com"}
        assert ok(await ben.get("/api/v1/programs")) == []


def env_paths(env: Env) -> dict[str, list[str]]:
    from app.main import create_app

    schema = create_app(env.db.settings).openapi()
    return {
        p: [m for m in ops if m in ("get", "post", "put", "patch", "delete")]
        for p, ops in schema["paths"].items()
    }


# ---------------------------------------------------------------------- the admin console


async def test_u8_u14_u15_u16_u17_u19_admin_console(env: Env) -> None:
    async with (
        team(env, "root@platform.example.com", "admin", org=None) as root,
        team(env, "rita@example.com", "recruiter") as rita,
    ):
        # U19: not for anyone else, on any /admin route.
        for path, methods in env_paths(env).items():
            if path.startswith("/api/v1/admin"):
                url = path.replace("{kind}", "institute").replace("{client_id}", str(uuid.uuid4()))
                url = url.replace("{plan_id}", str(uuid.uuid4())).replace("{key}", "pause_scoring")
                for method in methods:
                    res = await rita.request(method.upper(), url, json={})
                    assert res.status_code == 403, (method, path, res.status_code)

        # U8: a new institute starts a 30-day trial, with its first admin.
        made = ok(
            await root.post(
                "/api/v1/admin/institutes",
                json={
                    "name": "Hill College",
                    "admin_email": "dean@hill.example.com",
                    "admin_password": "secret-123",
                    "reason": "Pilot call 11 Dec",
                },
            ),
            201,
        )
        cid = made["row"]["id"]
        assert made["row"]["status"] == "trial" and made["row"]["trial_days_left"] in (29, 30)
        assert made["invite_code"] and [s["role"] for s in made["staff"]] == ["org_admin"]
        listed = ok(await root.get("/api/v1/admin/clients", params={"kind": "institute"}))
        assert "Hill College" in {r["name"] for r in listed["rows"]}

        async def act(**body: Any) -> dict[str, Any]:
            return ok(  # type: ignore[no-any-return]
                await root.post(f"/api/v1/admin/clients/institute/{cid}/actions", json=body)
            )

        before = made["row"]["trial_ends_at"]
        # U14: extend the trial.
        extended = await act(action="extend_trial", days=15, reason="Asked for more time")
        assert extended["row"]["trial_ends_at"] > before
        # Reasons are required.
        res = await root.post(
            f"/api/v1/admin/clients/institute/{cid}/actions",
            json={"action": "suspend", "reason": ""},
        )
        assert res.status_code == 422
        async with team(env, "staff@hill.example.com", "recruiter", org="Hill College") as staff:
            await act(action="suspend", reason="Unpaid invoice")
            error(await staff.post("/api/v1/openings", json=MANUAL), 402, "PLAN_INACTIVE")
            await act(action="resume", reason="Paid")
            assert (await staff.post("/api/v1/openings", json=MANUAL)).status_code == 201
        # Grants and U15 overrides change the limit at once.
        pool = (await act(action="grant", meter="match_check", qty=5, reason="Goodwill"))["meters"]
        assert meter({"meters": pool}, "match_check")["limit"] == 10 * 50 + 5
        until = (datetime.now(UTC) + timedelta(days=30)).isoformat()
        detail = await act(action="override", name="publish", value=1, until=until, reason="Test")
        assert meter(detail, "publish")["limit"] == 1 and "publish" in detail["overrides"]["limits"]
        detail = await act(action="clear_override", name="publish", reason="Done")
        assert meter(detail, "publish")["limit"] == 20
        history = detail["history"]
        assert [h["action"] for h in history][:3] == [
            "client.clear_override",
            "client.override",
            "client.grant",
        ]
        assert all(h["actor"] == "root@platform.example.com" and h["reason"] for h in history[:6])

        # U16: a new plan version; existing clients stay until moved.
        plans = ok(await root.get("/api/v1/admin/plans"))
        current = max(
            (p for p in plans if p["code"] == "institute_trial"), key=lambda p: p["version"]
        )
        newer = ok(
            await root.post(
                "/api/v1/admin/plans",
                json={"code": "institute_trial", "limits": {"match_check": 12}, "reason": "Pilot"},
            ),
            201,
        )
        assert newer["version"] == current["version"] + 1
        assert newer["entitlements"]["limits"]["match_check"] == 12
        # The other entitlements are copied (resume fixes stay on, ADR-0019).
        assert newer["entitlements"]["features"]["resume_fixes"] is True
        detail = ok(await root.get(f"/api/v1/admin/clients/institute/{cid}"))
        assert detail["row"]["plan_version"] == current["version"]
        moved = ok(
            await root.post(
                f"/api/v1/admin/plans/{current['id']}/move",
                json={"to_version": newer["version"], "reason": "Pilot"},
            )
        )
        assert moved["moved"] >= 1
        detail = ok(await root.get(f"/api/v1/admin/clients/institute/{cid}"))
        assert detail["row"]["plan_version"] == newer["version"]

        # U17: pause scoring for everyone.
        ok(
            await root.put(
                "/api/v1/admin/controls/pause_scoring",
                json={"on": True, "reason": "Provider outage"},
            )
        )
        async with student(env, "Zed") as zed:
            await upload(zed, "resume_single.pdf")
            error(await zed.post("/api/v1/me/tracked", json={"description": jd(9)}), 503, "PAUSED")
            assert await ledger(env, "zed@mail.example.com") == []
        controls = ok(
            await root.put(
                "/api/v1/admin/controls/pause_scoring", json={"on": False, "reason": "Back"}
            )
        )
        assert not next(c for c in controls if c["key"] == "pause_scoring")["on"]

        # U18: the numbers match the ledgers.
        numbers = ok(await root.get("/api/v1/admin/analytics"))
        async with env.db.sessionmaker() as session:
            trials = (
                await session.execute(
                    text(
                        "SELECT count(*) FROM subscriptions s JOIN plans p ON p.id = s.plan_id "
                        "WHERE s.is_current AND s.status = 'trial' AND s.user_id IS NOT NULL"
                    )
                )
            ).scalar_one()
        assert numbers["trial_students"] == trials
        assert numbers["trial_institutes"] >= 1
        audit = ok(await root.get("/api/v1/admin/history"))
        assert {"control.pause_scoring", "plan.new_version", "plan.move_clients"} <= {
            h["action"] for h in audit
        }


# ---------------------------------------------------------------------- upkeep and invites


async def test_trial_end_upkeep_warning_and_referral(env: Env) -> None:
    async with student(env, "Ola") as ola:
        code = ok(await ola.get("/api/v1/me/plan"))["referral_code"]
    async with student(env, "Pam", referral_code=code) as pam:
        plan = ok(await pam.get("/api/v1/me/plan"))
        # Invited: both get +2 jobs.
        assert meter(plan, "job_added")["limit"] == 5 + 2
    async with env.db.sessionmaker() as session:
        sub_limit = await _limit_for(session, "ola@mail.example.com")
    assert sub_limit == 5 + 2
    # U2: the trial ends; upkeep moves Ola to Free (without anyone signing in).
    await set_sub(
        env, email="ola@mail.example.com", trial_ends_at=datetime.now(UTC) - timedelta(minutes=1)
    )
    done = await upkeep.run(env.db.sessionmaker, env.db.settings)
    assert done.trials_ended == 1
    async with env.db.sessionmaker() as session:
        user = (
            (await session.execute(select(User).where(User.email == "ola@mail.example.com")))
            .unique()
            .scalar_one()
        )
        sub = await billing.subscription_for(session, user)
        assert sub is not None and sub.plan.code == "student_free"
        # The 80% warning, once per period.
        for n in range(3):
            await billing.hold(session, sub, meter="job_added", ref=f"job:{n}", user_id=user.id)
        await session.commit()
    first = await upkeep.run(env.db.sessionmaker, env.db.settings)
    second = await upkeep.run(env.db.sessionmaker, env.db.settings)
    assert (first.warnings_sent, second.warnings_sent) == (1, 0)


async def _limit_for(session: Any, email: str) -> int | None:
    user = (await session.execute(select(User).where(User.email == email))).unique().scalar_one()
    sub = await billing.subscription_for(session, user)
    assert sub is not None
    status = await billing.meter_status(session, sub, "job_added")
    return status.limit


async def test_gaps_across_jobs(env: Env) -> None:
    async with student(env, "Gia") as gia:
        await upload(gia, "resume_single.pdf")
        for n in range(2):
            env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
            ok(await gia.post("/api/v1/me/tracked", json={"description": jd(n)}), 202)
        await env.worker.run_until_idle()
        gaps = ok(await gia.get("/api/v1/me/gaps"))
        assert gaps["jobs_checked"] == 2 and gaps["locked"] == 0
        # Checked against the stored results: each requirement the resume doesn't show.
        async with env.db.sessionmaker() as session:
            missing = (
                await session.execute(
                    text(
                        "SELECT count(DISTINCT ce.criterion_key) FROM criterion_evaluations ce "
                        "JOIN job_candidates jc ON jc.run_id = ce.run_id "
                        "WHERE ce.outcome IN ('Fail', 'Unknown')"
                    )
                )
            ).scalar_one()
        assert len(gaps["gaps"]) == missing
        assert all(g["jobs"] == 2 for g in gaps["gaps"])  # the same rubric in both jobs
        await set_sub(
            env, email="gia@mail.example.com", plan_id=await _plan_id(env, "student_free")
        )
        free = ok(await gia.get("/api/v1/me/gaps"))
        assert len(free["gaps"]) <= 1 and free["locked"] == max(0, len(gaps["gaps"]) - 1)


# ---------------------------------------------------------------------- review findings


async def test_at_the_limit_a_new_job_is_refused_before_anything_is_made(env: Env) -> None:
    async with student(env, "Lim") as lim:
        await upload(lim, "resume_single.pdf")
        await set_sub(
            env,
            email="lim@mail.example.com",
            overrides={"limits": {"job_added": {"value": 0, "until": None}}},
        )
        res = await lim.post("/api/v1/me/tracked", json={"description": jd(1)})
        error(res, 402, "LIMIT_REACHED")
    async with env.db.sessionmaker() as session:
        jobs = (await session.execute(text("SELECT count(*) FROM jobs"))).scalar_one()
    assert jobs == 0  # no job, so no model read was queued
    assert await env.worker.run_until_idle() == 0


async def test_parallel_reads_of_an_ended_trial_make_one_free_plan(env: Env) -> None:
    async with student(env, "Par"):
        pass
    await set_sub(
        env,
        email="par@mail.example.com",
        trial_ends_at=datetime.now(UTC) - timedelta(days=40),
    )

    async def read() -> str:
        async with env.db.sessionmaker() as session:
            user = (
                (await session.execute(select(User).where(User.email == "par@mail.example.com")))
                .unique()
                .scalar_one()
            )
            sub = await billing.subscription_for(session, user)
            await session.commit()
            assert sub is not None
            # A late look rolls the Free plan to the month that contains today.
            assert sub.period_start <= datetime.now(UTC) < sub.period_end
            return sub.plan.code

    assert await asyncio.gather(read(), read(), read()) == ["student_free"] * 3
    async with env.db.sessionmaker() as session:
        current = (
            await session.execute(
                text("SELECT count(*) FROM subscriptions WHERE is_current AND user_id IS NOT NULL")
            )
        ).scalar_one()
    assert current == 1


async def test_two_signups_for_the_last_seat(env: Env) -> None:
    org = await institute(env, "One Seat College", plan="institute_trial")
    await set_sub(
        env, org="One Seat College", overrides={"limits": {"seats": {"value": 1, "until": None}}}
    )

    async def signup(n: int) -> int:
        async with client(env) as http:
            body = {
                "name": f"S{n}",
                "email": f"s{n}@seat.example.com",
                "password": "secret-123",
                "invite_code": org.invite_code,
            }
            return (await http.post("/api/v1/auth/signup", json=body)).status_code

    assert sorted(await asyncio.gather(signup(1), signup(2))) == [201, 402]


async def test_console_edge_cases(env: Env) -> None:
    async with team(env, "root@platform.example.com", "admin", org=None) as root:
        made = ok(await root.post("/api/v1/admin/institutes", json={"name": "Late College"}), 201)
        cid = made["row"]["id"]

        async def act(**body: Any) -> httpx.Response:
            return await root.post(f"/api/v1/admin/clients/institute/{cid}/actions", json=body)

        ok(await act(action="suspend", reason="Check"))
        await set_sub(env, org="Late College", trial_ends_at=datetime.now(UTC) - timedelta(days=1))
        # Resumed after its trial date: the trial ends, it doesn't become a paid plan.
        resumed = ok(await act(action="resume", reason="Check"))
        assert resumed["row"]["status"] == "ended"

        # The last version of a plan can't be retired.
        plans = ok(await root.get("/api/v1/admin/plans"))
        free = next(p for p in plans if p["code"] == "student_free")
        res = await root.post(
            f"/api/v1/admin/plans/{free['id']}/retire", json={"on": True, "reason": "Check"}
        )
        error(res, 422, "VALIDATION_FAILED")

    # A student whose trial ended (now on Free) can be given a new trial.
    async with student(env, "Ext"):
        pass
    await set_sub(env, email="ext@mail.example.com", trial_ends_at=datetime.now(UTC))
    async with env.db.sessionmaker() as session:
        sid = (
            await session.execute(select(User.id).where(User.email == "ext@mail.example.com"))
        ).scalar_one()
    async with team(env, "root@platform.example.com", "admin", org=None) as root:
        ok(await root.get(f"/api/v1/admin/clients/student/{sid}"))  # applies the end
        extended = ok(
            await root.post(
                f"/api/v1/admin/clients/student/{sid}/actions",
                json={"action": "extend_trial", "days": 3, "reason": "Asked nicely"},
            )
        )
        assert extended["row"]["plan_code"] == "student_trial"
        assert extended["row"]["status"] == "trial" and extended["row"]["trial_days_left"] in (2, 3)


async def test_a_crashed_open_search_is_given_back(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = env.db.settings
    settings.jsearch_api_key = __import__("pydantic").SecretStr("js-test")
    settings.student_search_monthly_credits = 5
    settings.openings_max_age_days = 900
    answer = json.loads((FIXTURES / "jsearch" / "search_fresher_india.json").read_text())

    async def broken(*_: Any, **__: Any) -> Any:
        raise RuntimeError("a bug while storing")

    monkeypatch.setattr(student_service.openings_service, "store", broken)
    async with student(env, "Cra"):
        pass
    async with env.db.sessionmaker() as session:
        user = (
            (await session.execute(select(User).where(User.email == "cra@mail.example.com")))
            .unique()
            .scalar_one()
        )
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json=answer, headers={"x-rapidapi-billing": "1"})
    )
    async with httpx.AsyncClient(transport=transport) as http, env.db.sessionmaker() as session:
        with pytest.raises(RuntimeError):
            await student_service.open_search(
                session,
                env.db.sessionmaker,
                env.db.storage,
                settings,
                user,
                "x role",
                http=http,
            )
    async with env.db.sessionmaker() as session:
        row = (await session.execute(select(StudentSearch.status, StudentSearch.credits))).one()
        states = (
            (
                await session.execute(
                    select(UsageEvent.state).where(UsageEvent.meter == "open_search")
                )
            )
            .scalars()
            .all()
        )
    assert tuple(row) == ("error", 0) and list(states) == ["refunded"]


async def test_adding_an_opening_whose_jd_was_already_read(env: Env, sites: FakeSites) -> None:
    """The second student gets the stored reading of the JD (no new read) and its job is
    made without error (regression: the job's row was stale after the prep step)."""
    async with team(env, "pub@example.com", "recruiter", org=None) as pub:
        opening = ok(await pub.post("/api/v1/openings", json=MANUAL), 201)
    async with student(env, "One") as one, student(env, "Two") as two:
        for who in (one, two):
            await upload(who, "resume_single.pdf")
        env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
        ok(await one.post("/api/v1/me/tracked", json={"opening_id": opening["id"]}), 202)
        await env.worker.run_until_idle()
        env.fake.add(claude_message(EVALUATION))
        added = ok(await two.post("/api/v1/me/tracked", json={"opening_id": opening["id"]}), 202)
        assert added["job_status"] == "ready" and added["company"]
        await env.worker.run_until_idle()
        assert ok(await two.get(f"/api/v1/me/tracked/{added['job_id']}"))["match"]["status"] == (
            "scored"
        )


async def test_feed_filters_and_best_fit_for_an_experienced_student(env: Env) -> None:
    """An experienced candidate narrows ~thousands of openings to their level and city,
    and sorts by how many of the skills each names their resume has (skills.fit)."""
    now = datetime.now(UTC)
    backend = "Python, FastAPI, PostgreSQL and AWS; Django REST APIs; some Terraform. " * 2
    nursing = "Patient care ward rounds clinical nursing shifts hospital bedside. " * 3

    def opening(title: str, description: str, *, seniority: str, city: str, h: int) -> Opening:
        return Opening(
            company_key="co0",
            company="Company 0",
            sector="IT",
            source="greenhouse",
            external_id=uuid.uuid4().hex,
            title=title,
            description=description,
            location=city,
            cities=[city],
            url="https://x.example.com",
            posted_at=now - timedelta(hours=h),
            first_seen_at=now - timedelta(hours=h),
            last_seen_at=now,
            role_family="software_engineering",
            tracks=["engineering"],
            seniority=seniority,
            skills=skills.weights(title, description),
        )

    async with env.db.sessionmaker() as session:
        session.add(OpeningCompany(key="co0", name="Company 0", sector="IT", source="greenhouse"))
        session.add_all(
            [
                opening("Senior Backend Engineer", backend, seniority="senior", city="Pune", h=5),
                opening("Senior Ward Nurse", nursing, seniority="senior", city="Pune", h=1),
                opening("Graduate Engineer", backend, seniority="entry", city="Pune", h=2),
                opening("Senior Data Engineer", backend, seniority="senior", city="Mumbai", h=3),
            ]
        )
        await session.commit()
    async with student(env, "Kiran") as kiran:  # the trial: every company
        await upload(kiran, "resume_single.pdf")
        newest = ok(await kiran.get("/api/v1/me/feed?seniority=senior&city=Pune"))
        assert newest["total"] == 2
        assert [o["title"] for o in newest["openings"]] == [
            "Senior Ward Nurse",
            "Senior Backend Engineer",
        ]
        # Each filter's counts ignore that filter, so the other choices show what they'd give.
        assert {f["key"]: f["count"] for f in newest["seniorities"]} == {"senior": 2, "entry": 1}
        assert {f["key"]: f["count"] for f in newest["cities"]} == {"Pune": 2, "Mumbai": 1}
        best = ok(await kiran.get("/api/v1/me/feed?seniority=senior&city=Pune&sort=fit"))
        assert [o["title"] for o in best["openings"]] == [
            "Senior Backend Engineer",
            "Senior Ward Nurse",
        ]
        top = best["openings"][0]
        assert top["fit"] == "many" and top["missing_skills"] == ["Terraform"]
        assert best["openings"][1]["fit"] is None  # names no skills: nothing to say


async def test_a_paid_plan_may_add_its_month_of_jobs_in_one_sitting(env: Env) -> None:
    """The hourly safety limit never stops a plan short of its own monthly jobs."""
    async with student(env, "Noor") as noor:
        await set_sub(
            env,
            email="noor@mail.example.com",
            plan_id=(await _plan_id(env, "student_standard")),
        )
        await upload(noor, "resume_single.pdf")
        env.db.settings.safety_jobs_per_hour = 2
        for n in range(4):  # over the hourly limit, within Standard's 30 a month
            env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
            ok(await noor.post("/api/v1/me/tracked", json={"description": jd(100 + n)}), 202)
        await env.worker.run_until_idle()
