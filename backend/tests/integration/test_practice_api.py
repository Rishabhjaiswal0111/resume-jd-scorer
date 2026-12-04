"""Interview practice end to end (docs/adr/0016).

A recruiter publishes a job; its JD is read, and the worker writes the practice questions
(one LLM call for the job). A candidate checks their match and gets the questions ordered
by their own result: what the resume doesn't show first. Ticks and notes are theirs; the
team sees counts only and can switch the section off.

Real Postgres; fake LLM, fake web and fake careers sites.
"""

from typing import Any

import pytest
from sqlalchemy import text

from tests.fakes import claude_message
from tests.integration.test_openings_api import MANUAL, FakeSites, ok
from tests.integration.test_openings_api import sites as sites
from tests.integration.test_prep_api import RUBRIC, Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import candidate, keys, team, upload
from tests.integration.test_workspace_api import EVALUATION

pytestmark = pytest.mark.integration

# The model's questions for the fixture rubric, plus two it must not keep: a key that
# wasn't asked for and a repeat. c_frontend_only (must_avoid) is not asked for at all.
ASKED = [c["key"] for c in RUBRIC["criteria"] if c["operator"] != "must_avoid"]
PRACTICE = {
    "questions": [
        {
            "criterion_key": key,
            "question": f"Tell me about your {key[2:].replace('_', ' ')}.",
            "good_answer": ["A real example", "The result"],
        }
        for key in ASKED
    ]
    + [
        {"criterion_key": "c_python_apis", "question": "Again?", "good_answer": ["x", "y"]},
        {"criterion_key": "c_made_up", "question": "Invented?", "good_answer": ["x", "y"]},
    ]
}
NOTE = "Built the billing API at my internship; cut p95 from 900 to 200 ms."


async def rows(env: Env, sql: str) -> list[Any]:
    async with env.db.sessionmaker() as session:
        return list((await session.execute(text(sql))).all())


async def test_practice_questions_follow_the_candidates_gaps(env: Env, sites: FakeSites) -> None:
    env.db.settings.practice_enabled = True
    async with (
        team(env, "rita@example.com", "recruiter") as rita,
        candidate(env, "Asha") as asha,
        candidate(env, "Bilal") as bilal,
    ):
        oid = ok(await rita.post("/api/v1/openings", json=MANUAL), 201)["id"]
        await upload(asha, "resume_single.pdf")
        # Before a match there is nothing to practise against.
        assert (await asha.get(f"/api/v1/me/jobs/{oid}/practice")).status_code == 404

        env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION), claude_message(PRACTICE))
        ok(await asha.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        # read the JD, score Asha, gather prep, write the practice questions
        assert await env.worker.run_until_idle() == 4

        view = ok(await asha.get(f"/api/v1/me/jobs/{oid}/practice"))
        assert view["status"] == "ready"
        order = [(q["key"], q["focus"]) for q in view["questions"]]
        # Prepare (partly / missing) first; then what the resume shows, high importance
        # first; then the two general questions. One question per requirement asked for.
        assert order == [
            ("c_written_english", "prepare"),
            ("c_open_source", "prepare"),
            ("c_python_apis", "show"),
            ("c_postgresql", "show"),
            ("c_years_experience", "show"),
            ("c_aws", "show"),
            ("c_kafka", "show"),
            ("c_mentoring", "show"),
            ("q_intro", "general"),
            ("q_why_company", "general"),
        ]
        assert view["total"] == 10 and view["practised"] == 0
        found = {q["key"]: q["found"] for q in view["questions"]}
        # What the resume shows is repeated only where it shows something.
        assert found["c_python_apis"] and found["c_postgresql"]
        assert found["c_open_source"] is None  # "none"
        assert found["c_written_english"] is None  # "not stated"
        first = view["questions"][0]
        assert first["requirement"] and first["good_answer"]
        assert view["questions"][-1]["question"].startswith("Why do you want to join ")
        # Prep review is on and nothing is approved, but practice comes from the JD the
        # team published: it doesn't wait for the prep approval.
        assert ok(await asha.get(f"/api/v1/me/jobs/{oid}/prep"))["pack"]["fetched_at"] is None

        # Notes alone count as practising; untick keeps the notes.
        saved = ok(
            await asha.patch(
                f"/api/v1/me/jobs/{oid}/practice/c_open_source", json={"notes": f"  {NOTE} "}
            )
        )
        q = {x["key"]: x for x in saved["questions"]}
        assert q["c_open_source"]["practised"] is True and q["c_open_source"]["notes"] == NOTE
        ok(await asha.patch(f"/api/v1/me/jobs/{oid}/practice/q_intro", json={"practised": True}))
        again = ok(
            await asha.patch(f"/api/v1/me/jobs/{oid}/practice/q_intro", json={"practised": False})
        )
        assert again["practised"] == 1
        bad = await asha.patch(f"/api/v1/me/jobs/{oid}/practice/c_made_up", json={})
        assert bad.status_code == 404
        long = await asha.patch(
            f"/api/v1/me/jobs/{oid}/practice/q_intro", json={"notes": "x" * 4001}
        )
        assert long.status_code == 422

        # Another candidate never sees or changes Asha's practice.
        assert (await bilal.get(f"/api/v1/me/jobs/{oid}/practice")).status_code == 404
        res = await bilal.patch(f"/api/v1/me/jobs/{oid}/practice/q_intro", json={"practised": True})
        assert res.status_code == 404

        # The team: the questions and a count per application, never the notes.
        jid = ok(await rita.get("/api/v1/jobs"))[0]["id"]
        team_view = ok(await rita.get(f"/api/v1/jobs/{jid}/practice"))
        assert team_view["status"] == "ready" and team_view["shown"] is True
        assert [x["key"] for x in team_view["questions"]] == [*ASKED, "q_intro", "q_why_company"]
        apps = ok(await rita.get(f"/api/v1/jobs/{jid}/candidates"))
        assert apps[0]["engagement"]["practised"] == 1
        assert apps[0]["engagement"]["practice_total"] == 10
        for path in (f"/api/v1/jobs/{jid}/candidates", f"/api/v1/jobs/{jid}/practice"):
            body = (await rita.get(path)).text
            assert NOTE not in body and "notes" not in keys(ok(await rita.get(path)))
        assert (await asha.get(f"/api/v1/jobs/{jid}/practice")).status_code == 403

        # Switched off: candidates lose the section; the team still sees the questions.
        ok(await rita.patch(f"/api/v1/jobs/{jid}", json={"prep_hidden_sections": ["practice"]}))
        assert (await asha.get(f"/api/v1/me/jobs/{oid}/practice")).status_code == 404
        assert ok(await rita.get(f"/api/v1/jobs/{jid}/practice"))["shown"] is False
        ok(await rita.patch(f"/api/v1/jobs/{jid}", json={"prep_hidden_sections": []}))
        back = ok(await asha.get(f"/api/v1/me/jobs/{oid}/practice"))
        assert back["practised"] == 1  # nothing was lost while it was off

    # One call for the job, recorded with its purpose; the checks dropped two questions;
    # the duration is stored.
    [(status, dropped, duration, count)] = await rows(
        env,
        "SELECT status, dropped, duration_ms, jsonb_array_length(questions) FROM practice_sets",
    )
    assert (status, dropped, count) == ("ready", 2, len(ASKED)) and duration is not None
    calls = await rows(env, "SELECT purpose, trigger FROM llm_calls WHERE purpose = 'practice'")
    assert calls == [("practice", "practice")]


async def test_switched_off_writes_nothing(env: Env, sites: FakeSites) -> None:
    env.db.settings.practice_enabled = False
    async with team(env, "rita@example.com", "recruiter") as rita:
        ok(await rita.post("/api/v1/openings", json=MANUAL), 201)
        env.fake.add(claude_message(RUBRIC))
        assert await env.worker.run_until_idle() == 2  # read the JD, gather prep
        jid = ok(await rita.get("/api/v1/jobs"))[0]["id"]
        assert ok(await rita.get(f"/api/v1/jobs/{jid}/practice"))["status"] == "none"
    assert await rows(env, "SELECT id FROM practice_sets") == []


async def test_a_failed_set_is_reported_not_retried_forever(env: Env, sites: FakeSites) -> None:
    env.db.settings.practice_enabled = True
    async with team(env, "rita@example.com", "recruiter") as rita:
        ok(await rita.post("/api/v1/openings", json=MANUAL), 201)
        # The JD is read; the practice call gets no usable answer (provider errors).
        env.fake.add(claude_message(RUBRIC))
        assert await env.worker.run_until_idle() == 3
        assert await env.worker.run_until_idle() == 0
        jid = ok(await rita.get("/api/v1/jobs"))[0]["id"]
        view = ok(await rita.get(f"/api/v1/jobs/{jid}/practice"))
        assert view["status"] == "failed" and view["questions"] == []
        assert view["error_message"]  # the team sees why
        [(code, duration)] = await rows(env, "SELECT error_code, duration_ms FROM practice_sets")
        assert code and duration is not None

        # The team retries it; the worker writes it this time.
        env.fake.add(claude_message(PRACTICE))
        again = ok(await rita.post(f"/api/v1/jobs/{jid}/practice/retry"))
        assert again["status"] == "queued" and again["error_message"] is None
        assert await env.worker.run_until_idle() == 1
        view = ok(await rita.get(f"/api/v1/jobs/{jid}/practice"))
        assert view["status"] == "ready" and len(view["questions"]) == len(ASKED) + 2
        # Only a failed set can be retried.
        res = await rita.post(f"/api/v1/jobs/{jid}/practice/retry")
        assert res.status_code == 422
