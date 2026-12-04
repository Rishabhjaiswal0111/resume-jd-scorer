"""Team analytics (docs/adr/0015): actions first, combined numbers, every job and candidate
account, and one candidate's profile. Two team accounts, three candidate accounts."""

import uuid
from typing import Any

import pytest
from sqlalchemy import text

from app.services import analytics_service
from tests.fakes import claude_message
from tests.integration.test_openings_api import MANUAL, FakeSites, ok
from tests.integration.test_openings_api import sites as sites
from tests.integration.test_prep_api import RUBRIC, Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import candidate, report, team, upload
from tests.integration.test_workspace_api import EVALUATION

pytestmark = pytest.mark.integration


def kinds(data: dict[str, Any]) -> list[str]:
    return [a["kind"] for a in data["actions"]]


async def sql(env: Env, statement: str, **params: Any) -> None:
    async with env.db.sessionmaker() as session:
        await session.execute(text(statement), params)
        await session.commit()


async def test_actions_numbers_and_one_candidate_across_jobs(env: Env, sites: FakeSites) -> None:
    async with (
        team(env, "rita@example.com", "recruiter") as rita,
        team(env, "ada@example.com", "admin") as ada,
        candidate(env, "Asha") as asha,
        candidate(env, "Bilal") as bilal,
        candidate(env, "Chen") as chen,
    ):
        empty = ok(await rita.get("/api/v1/analytics"))
        assert empty["totals"]["candidate_accounts"] == 3 and empty["jobs"] == []
        # Chen never adds a resume: a nudge for the team, with the name.
        no_resume = next(a for a in empty["actions"] if a["kind"] == "no_resume")
        assert no_resume["count"] == 3 and "Chen Kumar" in no_resume["people"]

        opening = ok(await rita.post("/api/v1/openings", json=MANUAL), 201)
        oid = opening["id"]
        await upload(asha, "resume_single.pdf")
        await upload(bilal, "resume_two_column.pdf")
        env.fake.add(claude_message(RUBRIC), claude_message(EVALUATION), claude_message(EVALUATION))
        ok(await asha.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        ok(await bilal.post(f"/api/v1/me/jobs/{oid}/match"), 202)
        assert await env.worker.run_until_idle() == 4
        jid = ok(await rita.get("/api/v1/jobs"))[0]["id"]

        # Review is on and nothing is approved: the first, urgent action, for its owner.
        data = ok(await rita.get("/api/v1/analytics"))
        first = data["actions"][0]
        assert (first["kind"], first["tone"], first["mine"], first["count"]) == (
            "approve_prep",
            "urgent",
            True,
            2,
        )
        assert first["job_id"] == jid
        # Team-wide: the admin sees it too, as Rita's to do.
        admin_view = ok(await ada.get("/api/v1/analytics"))
        theirs = next(a for a in admin_view["actions"] if a["kind"] == "approve_prep")
        assert theirs["mine"] is False and theirs["owner"] == "Rita"
        [job] = data["jobs"]
        assert (job["applied"], job["scored"], job["prep_state"], job["mine"]) == (
            2,
            2,
            "needs_approval",
            True,
        )
        assert job["avg_score"] is not None and job["best_score"] is not None

        # Bilal is a strong fit (set directly: the fake grades everyone alike).
        await sql(
            env,
            """UPDATE scoring_runs SET score = 82,
                 breakdown = jsonb_set(coalesce(breakdown, '{}'), '{verdict}', '"Strong fit"')
               WHERE id = (SELECT jc.run_id FROM job_candidates jc
                           JOIN candidates c ON c.id = jc.candidate_id
                           JOIN users u ON u.id = c.user_id WHERE u.name = 'Bilal Kumar')""",
        )
        ok(await rita.post(f"/api/v1/jobs/{jid}/prep/approve"))
        data = ok(await rita.get("/api/v1/analytics"))
        assert "approve_prep" not in kinds(data)
        nudge = next(a for a in data["actions"] if a["kind"] == "nudge_prep")
        # Strong first is not promised; both are good matches with no prep opened yet.
        assert set(nudge["people"]) == {"Bilal Kumar", "Asha Kumar"}
        assert nudge["tone"] == "attention"

        # Asha prepares and reports an article; Bilal opens prep (no longer quiet).
        pack = ok(await asha.get(f"/api/v1/me/jobs/{oid}/prep"))["pack"]
        video, article = pack["topics"][0]["videos"][0], pack["topics"][0]["news"][0]
        await asha.post(
            f"/api/v1/me/jobs/{oid}/prep/events",
            json=report(
                [
                    {"type": "open"},
                    {"type": "active", "seconds": 120},
                    {"type": "video_play", "item_id": video["id"]},
                    {"type": "video_watch", "item_id": video["id"], "seconds": 90},
                ]
            ),
        )
        ok(
            await asha.post(
                f"/api/v1/me/jobs/{oid}/prep/report",
                json={"item_id": article["id"], "reason": "misleading"},
            ),
            204,
        )
        await bilal.post(
            f"/api/v1/me/jobs/{oid}/prep/events",
            json=report([{"type": "open"}, {"type": "active", "seconds": 10}]),
        )
        # A check that failed.
        await sql(
            env,
            """UPDATE job_candidates SET status = 'failed' WHERE candidate_id IN
                 (SELECT c.id FROM candidates c JOIN users u ON u.id = c.user_id
                  WHERE u.name = 'Asha Kumar')""",
        )
        data = ok(await rita.get("/api/v1/analytics"))
        assert "nudge_prep" not in kinds(data)
        reports = next(a for a in data["actions"] if a["kind"] == "review_reports")
        assert reports["count"] == 1
        retry = next(a for a in data["actions"] if a["kind"] == "retry_checks")
        assert retry["people"] == ["Asha Kumar"]
        # Hiding the reported item clears that action.
        ok(await rita.post(f"/api/v1/jobs/{jid}/prep/hidden", json={"url": article["url"]}))
        assert "review_reports" not in kinds(ok(await rita.get("/api/v1/analytics")))

        totals = data["totals"]
        assert (totals["candidate_accounts"], totals["with_resume"], totals["applications"]) == (
            3,
            2,
            2,
        )
        assert (totals["prep_opened"], totals["engaged"], totals["active_7d"]) == (2, 1, 2)
        assert totals["strong_fits"] == 1 and totals["good_fits"] >= 1
        rows = {c["name"]: c for c in data["candidates"]}
        asha_row = rows["Asha Kumar"]
        assert asha_row["email"] == "asha@students.example.com"
        assert asha_row["program"] == "MBA 2027 · Marketing"
        # 120 s reported, but a visit can't be longer than its wall-clock time + 1 minute.
        assert (asha_row["applications"], asha_row["videos"], asha_row["active_seconds"]) == (
            1,
            1,
            60,
        )
        assert rows["Bilal Kumar"]["best_score"] == "82"
        assert rows["Bilal Kumar"]["best_verdict"] == "Strong fit"
        assert rows["Chen Kumar"]["resumes"] == 0 and rows["Chen Kumar"]["applications"] == 0
        # By programme: every one on the list, with its students' applications and prep.
        progs = {p["name"]: p for p in data["programs"]}
        assert list(progs) == [
            "MBA 2027 · Finance",
            "MBA 2027 · Marketing",
            "MBA 2027 · Operations",
        ]
        marketing = progs["MBA 2027 · Marketing"]
        assert (marketing["students"], marketing["applications"], marketing["opened"]) == (1, 1, 1)
        assert marketing["engaged"] == 1 and marketing["active_seconds"] == 60
        assert (
            progs["MBA 2027 · Finance"]["students"],
            progs["MBA 2027 · Finance"]["applications"],
        ) == (1, 0)

        # One job by programme: who matched, who prepared; then each applicant.
        per_job = ok(await ada.get(f"/api/v1/analytics/jobs/{jid}"))
        assert per_job["job"]["job_id"] == jid and per_job["job"]["owner"] == "Rita"
        assert [p["name"] for p in per_job["programs"]] == [
            "MBA 2027 · Marketing",  # opened and watched: most engaged first
            "MBA 2027 · Operations",
        ]
        ops = per_job["programs"][1]
        assert (ops["students"], ops["applications"], ops["good_fits"], ops["opened"]) == (
            1,
            1,
            1,
            1,
        )
        assert ops["avg_score"] == "82"
        assert [(a["name"], a["program"], a["score"]) for a in per_job["applicants"]] == [
            ("Bilal Kumar", "MBA 2027 · Operations", "82"),
            ("Asha Kumar", "MBA 2027 · Marketing", None),  # failed check: no score
        ]
        assert (await rita.get(f"/api/v1/analytics/jobs/{uuid.uuid4()}")).status_code == 404

        # One candidate, every application, with activity; from either team account.
        profile = ok(await ada.get(f"/api/v1/analytics/candidates/{asha_row['user_id']}"))
        assert profile["email"] == "asha@students.example.com" and profile["videos"] == 1
        [app] = profile["applications"]
        assert app["job_title"] == job["title"] and app["owner"] == "Rita"
        assert app["mine"] is False and app["resume_filename"] == "resume_single.pdf"
        assert app["engagement"]["active_seconds"] == 60 and app["prep_state"] == "shared"
        assert ok(await rita.get(f"/api/v1/analytics/candidates/{asha_row['user_id']}"))[
            "applications"
        ][0]["mine"]
        # Not a candidate account (a team member's id): not found.
        me = ok(await rita.get("/api/v1/auth/me"))
        assert (await rita.get(f"/api/v1/analytics/candidates/{me['id']}")).status_code == 404

        # Prep switched off with applicants: said so.
        ok(await rita.patch(f"/api/v1/jobs/{jid}", json={"prep_shown": False}))
        data = ok(await rita.get("/api/v1/analytics"))
        assert data["jobs"][0]["prep_state"] == "off" and "prep_off" in kinds(data)

        # Candidates never see analytics.
        assert (await chen.get("/api/v1/analytics")).status_code == 403
        assert (
            await chen.get(f"/api/v1/analytics/candidates/{asha_row['user_id']}")
        ).status_code == 403
        assert (await chen.get(f"/api/v1/analytics/jobs/{jid}")).status_code == 403


def test_actions_come_urgent_first_then_mine() -> None:
    assert analytics_service._TONE_ORDER == {"urgent": 0, "attention": 1, "info": 2}
