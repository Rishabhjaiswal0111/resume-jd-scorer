"""Resume fixes for one match (docs/adr/0019). Real Postgres; fake model.

- Written once per check, only when asked; a failed set can be asked for again.
- The prompt gets only the requirements the resume misses or partly shows, and the resume
  with personal details redacted.
- Plans: everything on Trial/Standard; one fix (and how many more) on Free; not offered
  on an institute's Standard plan.
"""

import re
from typing import Any

import httpx2
import pytest
from httpx import AsyncClient
from sqlalchemy import select, text

from app.db.models import ResumeFixSet, User
from app.pipeline.pii import EMAIL_TOKEN
from app.pipeline.resume_fixes import GAP_OUTCOMES
from tests.fakes import claude_message
from tests.integration.test_openings_api import MANUAL, FakeSites, ok
from tests.integration.test_openings_api import sites as sites
from tests.integration.test_plans_and_limits import _plan_id, error, jd, set_sub, student
from tests.integration.test_prep_api import RUBRIC, Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import institute, team, upload
from tests.integration.test_workspace_api import EVALUATION

pytestmark = pytest.mark.integration
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


async def gap_keys(env: Env) -> list[str]:
    """The fixable requirements the stored evaluation didn't meet (what the prompt gets)."""
    fixable = {
        c["key"]
        for c in RUBRIC["criteria"]
        if c["attribute"] in {"hard_skills", "soft_skills", "experience", "education", "other"}
        and c["operator"] not in {"must_avoid", "may_avoid"}
        and not c.get("verify_in_screening")
    }
    async with env.db.sessionmaker() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT DISTINCT criterion_key FROM criterion_evaluations "
                    "WHERE outcome = ANY(:o)"
                ),
                {"o": list(GAP_OUTCOMES)},
            )
        ).scalars()
    return sorted(k for k in rows if k in fixable)


def answer(keys: list[str], *, extra: bool = True) -> dict[str, Any]:
    fixes = [
        {
            "criterion_key": k,
            "suggestion": f"  Built   the {k} pipeline described under Projects  ",
            "place": "Projects",
            "only_if": "Only if you built it yourself",
        }
        for k in keys
    ]
    if extra:  # an unknown key and a repeat: dropped by the checks
        fixes += [
            {**fixes[0], "criterion_key": keys[0]},
            {"criterion_key": "c_made_up", "suggestion": "x", "place": "x", "only_if": "x"},
        ]
    return {"fixes": fixes}


async def scored_job(env: Env, http: AsyncClient) -> str:
    await upload(http, "resume_single.pdf")
    env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION))
    job = ok(await http.post("/api/v1/me/tracked", json={"description": jd(1)}), 202)
    await env.worker.run_until_idle()
    return str(job["job_id"])


async def test_fixes_are_written_once_on_request_with_the_resume_redacted(env: Env) -> None:
    async with student(env, "Fia") as fia:  # the trial: every fix
        job = await scored_job(env, fia)
        base = f"/api/v1/me/tracked/{job}/fixes"
        assert ok(await fia.get(base)) == {
            "status": "none",
            "fixes": [],
            "locked": 0,
            "message": None,
        }
        keys = await gap_keys(env)
        assert keys, "the fixture evaluation should miss something"

        # A failed call can be asked for again.
        refused = httpx2.Response(
            400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "x"}}
        )
        env.fake.add(refused)
        assert ok(await fia.post(base), 202)["status"] == "queued"
        await env.worker.run_until_idle()
        failed = ok(await fia.get(base))
        assert failed["status"] == "failed" and failed["message"]

        env.fake.add(claude_message(answer(keys)))
        ok(await fia.post(base), 202)
        await env.worker.run_until_idle()
        view = ok(await fia.get(base))
        assert view["status"] == "ready" and view["locked"] == 0
        assert {f["key"] for f in view["fixes"]} == set(keys)
        first = view["fixes"][0]
        assert first["suggestion"] == f"Built the {first['key']} pipeline described under Projects"
        assert first["requirement"] and first["outcome"] in {"missing", "partly", "unclear"}

        # Asking again writes nothing new (the fake has no answer queued: a call would fail).
        assert ok(await fia.post(base), 202)["status"] == "ready"
        assert await env.worker.run_until_idle() == 0

    prompt = env.fake.requests[-1]["messages"][-1]["content"]
    resume = prompt.split("<resume>", 1)[1]
    assert EMAIL.search(resume) is None and EMAIL_TOKEN in resume
    for key in keys:
        assert f"key: {key}" in prompt
    async with env.db.sessionmaker() as session:
        fix_set = (await session.execute(select(ResumeFixSet))).scalar_one()
        user_id = (
            await session.execute(select(User.id).where(User.email == "fia@mail.example.com"))
        ).scalar_one()
        purposes = (
            await session.execute(
                text("SELECT purpose, user_id FROM llm_calls ORDER BY created_at")
            )
        ).all()
    assert fix_set.dropped == 2 and fix_set.user_id == user_id and fix_set.llm_call_id
    # Traced to the student (cost per client in the console).
    assert [p for p, _ in purposes][-1] == "resume_fix" and purposes[-1][1] == user_id


async def test_free_sees_one_fix_and_an_institute_standard_plan_none(
    env: Env, sites: FakeSites
) -> None:
    async with student(env, "Fen") as fen:
        job = await scored_job(env, fen)
        await set_sub(
            env, email="fen@mail.example.com", plan_id=await _plan_id(env, "student_free")
        )
        keys = await gap_keys(env)
        env.fake.add(claude_message(answer(keys, extra=False)))
        ok(await fen.post(f"/api/v1/me/tracked/{job}/fixes"), 202)
        await env.worker.run_until_idle()
        view = ok(await fen.get(f"/api/v1/me/tracked/{job}/fixes"))
        assert len(view["fixes"]) == 1 and view["locked"] == len(keys) - 1

    org = await institute(env, "Std College", plan="institute_standard")
    async with team(env, "head@std.example.com", "org_admin", org="Std College") as head:
        env.fake.add(claude_message(RUBRIC))
        opening = ok(await head.post("/api/v1/openings", json=MANUAL), 201)
        await env.worker.run_until_idle()
        async with student(env, "Ivy", code=org.invite_code) as ivy:
            await upload(ivy, "resume_single.pdf")
            env.fake.add(claude_message(EVALUATION))
            ok(await ivy.post(f"/api/v1/me/jobs/{opening['id']}/match"), 202)
            await env.worker.run_until_idle()
            for method in ("get", "post"):
                res = await ivy.request(method.upper(), f"/api/v1/me/jobs/{opening['id']}/fixes")
                error(res, 403, "FEATURE_NOT_IN_PLAN")


async def test_no_fixes_before_a_match(env: Env) -> None:
    async with student(env, "Nox") as nox:
        await upload(nox, "resume_single.pdf")
        env.fake.add(claude_message(RUBRIC))
        rejected = httpx2.Response(
            400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "x"}}
        )
        env.fake.add(rejected)
        job = ok(await nox.post("/api/v1/me/tracked", json={"description": jd(2)}), 202)
        await env.worker.run_until_idle()  # the score failed
        res = await nox.post(f"/api/v1/me/tracked/{job['job_id']}/fixes")
        error(res, 404, "NOT_FOUND")
