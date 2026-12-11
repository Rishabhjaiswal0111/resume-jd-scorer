"""The ops tab (docs/adr/0020): anyone by email, trials for any email, daily numbers.
Real Postgres; each test names what an ops person does."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app.db.models import TrialOffer, User
from tests.integration.test_openings_api import ok
from tests.integration.test_plans_and_limits import error, student
from tests.integration.test_prep_api import Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import institute, team

pytestmark = pytest.mark.integration
ROOT = "root@platform.example.com"


async def trial(root: AsyncClient, email: str, action: str, **extra: Any) -> httpx.Response:
    body = {"email": email, "action": action, "reason": "Ops check", **extra}
    return await root.post("/api/v1/admin/ops/trial", json=body)


async def person(root: AsyncClient, email: str) -> dict[str, Any]:
    return ok(await root.post("/api/v1/admin/ops/person", json={"email": email}))  # type: ignore[no-any-return]


async def test_a_trial_for_an_email_with_no_account_starts_at_sign_up(env: Env) -> None:
    email = "nova@mail.example.com"
    async with team(env, ROOT, "admin", org=None) as root:
        found = await person(root, "  NOVA@mail.example.com ")
        assert found["email"] == email and found["account"] is None
        assert found["target"] == "offer" and found["offers"] == []

        made = ok(await trial(root, email, "start", days=21))
        assert [(o["days"], o["used_at"]) for o in made["offers"]] == [(21, None)]
        error(await trial(root, email, "start", days=5), 422, "VALIDATION_FAILED")  # one open
        assert ok(await trial(root, email, "extend", days=5))["offers"][0]["days"] == 26
        # Trials paused for everyone else: a promised trial still starts.
        ok(
            await root.put(
                "/api/v1/admin/controls/pause_trials", json={"on": True, "reason": "Ops check"}
            )
        )

    async with student(env, "Nova"):
        pass

    async with team(env, ROOT, "admin", org=None) as root:
        found = await person(root, email)
        assert found["target"] == "student" and found["account"]["verified"]
        assert found["client"]["plan_code"] == "student_trial"
        assert found["client"]["trial_days_left"] in (25, 26)
        assert found["offers"][0]["used_at"] is not None

        # Stop it: Free at once.
        stopped = ok(await trial(root, email, "end"))
        assert stopped["client"]["plan_code"] == "student_free"
        error(await trial(root, email, "end"), 422, "VALIDATION_FAILED")  # not on a trial

        # A new one, then longer; a second start while it runs is refused.
        again = ok(await trial(root, email, "start", days=10))
        assert again["client"]["plan_code"] == "student_trial"
        assert again["client"]["trial_days_left"] in (9, 10)
        error(await trial(root, email, "start"), 422, "VALIDATION_FAILED")
        longer = ok(await trial(root, email, "extend", days=4))
        assert longer["client"]["trial_days_left"] in (13, 14)
        actions = [h["action"] for h in longer["history"]]
        assert actions[:3] == ["client.extend_trial", "client.start_trial", "client.end_trial"]

        # On a paid plan a trial can't replace it.
        sid = found["account"]["id"]
        ok(
            await root.post(
                f"/api/v1/admin/clients/student/{sid}/actions",
                json={"action": "change_plan", "plan_code": "student_standard", "reason": "Paid"},
            )
        )
        error(await trial(root, email, "start"), 422, "VALIDATION_FAILED")


async def test_stopped_and_lapsed_offers_are_not_used(env: Env) -> None:
    async with team(env, ROOT, "admin", org=None) as root:
        ok(await trial(root, "gone@mail.example.com", "start", days=30))
        stopped = ok(await trial(root, "gone@mail.example.com", "end"))
        assert stopped["offers"][0]["cancelled_at"] is not None
        error(
            await trial(root, "gone@mail.example.com", "extend", days=2), 422, "VALIDATION_FAILED"
        )
        ok(await trial(root, "late@mail.example.com", "start", days=30))
        history = ok(await root.get("/api/v1/admin/history"))
        assert {"trial_offer.start", "trial_offer.end"} <= {h["action"] for h in history}
    async with env.db.sessionmaker() as session:
        await session.execute(
            update(TrialOffer)
            .where(TrialOffer.email == "late@mail.example.com")
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()

    async with student(env, "Gone"), student(env, "Late"):
        pass
    async with team(env, ROOT, "admin", org=None) as root:
        for email in ("gone@mail.example.com", "late@mail.example.com"):
            client = (await person(root, email))["client"]
            # The usual trial, not the offer's 30 days.
            assert client["plan_code"] == "student_trial" and client["trial_days_left"] in (6, 7)


async def test_institute_accounts_act_on_the_institute(env: Env) -> None:
    hill = await institute(env, "Hill College", plan="institute_trial")
    async with student(env, "Ravi", code=hill.invite_code):
        pass
    async with (
        team(env, ROOT, "admin", org=None) as root,
        team(env, "dean@hill.example.com", "org_admin", org="Hill College"),
    ):
        dean = await person(root, "dean@hill.example.com")
        assert dean["target"] == "institute" and dean["account"]["institute"] == "Hill College"
        assert dean["client"]["status"] == "trial"
        assert ok(await trial(root, "dean@hill.example.com", "end"))["client"]["status"] == "ended"
        restarted = ok(await trial(root, "dean@hill.example.com", "start", days=15))
        assert restarted["client"]["status"] == "trial"
        assert restarted["client"]["trial_days_left"] in (14, 15)
        assert restarted["history"][0]["action"] == "client.start_trial"

        # A student who joined with the code: their access is the institute's.
        ravi = await person(root, "ravi@mail.example.com")
        assert ravi["target"] == "none" and "Hill College" in ravi["note"]
        assert ravi["account"]["institute"] == "Hill College"
        assert ravi["client"]["kind"] == "institute"
        error(await trial(root, "ravi@mail.example.com", "start"), 422, "VALIDATION_FAILED")

        # Neither the platform's own account nor a recruiter outside an institute.
        me = await person(root, ROOT)
        assert me["target"] == "none" and me["note"]
        error(await trial(root, ROOT, "start"), 422, "VALIDATION_FAILED")
        error(await trial(root, "not-an-email", "start"), 422, "VALIDATION_FAILED")


async def test_daily_numbers_count_today_in_the_ops_time_zone(env: Env) -> None:
    env.db.settings.email_verification_required = True
    async with student(env, "Asha"), student(env, "Bina"):
        pass
    async with env.db.sessionmaker() as session:
        # Bina signed up two days ago and never confirmed: on the follow-up list.
        await session.execute(
            update(User)
            .where(User.email == "bina@mail.example.com")
            .values(created_at=datetime.now(UTC) - timedelta(days=2))
        )
        await session.commit()
        bina = (
            await session.execute(select(User.id).where(User.email == "bina@mail.example.com"))
        ).scalar_one()
    env.db.settings.email_verification_required = False
    async with team(env, ROOT, "admin", org=None) as root:
        ok(await root.post("/api/v1/admin/institutes", json={"name": "Coast School"}), 201)
        daily = ok(await root.get("/api/v1/admin/ops/daily", params={"days": 7}))
        assert daily["timezone"] == "Asia/Kolkata" and len(daily["days"]) == 7
        today = daily["days"][0]
        assert daily["days"][0]["day"] > daily["days"][1]["day"]
        assert (today["signups"], today["institutes"], today["verified"]) == (1, 1, 0)
        # Asha and the school are new, Bina is two days old: also new this week.
        assert sum(d["signups"] for d in daily["days"]) == 2
        assert {"Asha Rao", "Bina Rao", "Coast School"} <= {r["name"] for r in daily["new_clients"]}
        # The school's 30-day trial isn't ending soon.
        assert "Coast School" not in {r["name"] for r in daily["trials_ending"]}
        assert [u["id"] for u in daily["unverified"]] == [str(bina)]
        # The ops account itself signed in today.
        assert today["active"] >= 1
        assert today["paid_started"] == 0

        # Asha pays (Standard), then upgrades (Intensive): one new paying client, not two.
        sid = (await person(root, "asha@mail.example.com"))["account"]["id"]
        for code in ("student_standard", "student_intensive"):
            ok(
                await root.post(
                    f"/api/v1/admin/clients/student/{sid}/actions",
                    json={"action": "change_plan", "plan_code": code, "reason": "Paid offline"},
                )
            )
        daily = ok(await root.get("/api/v1/admin/ops/daily", params={"days": 1}))
        assert daily["days"][0]["paid_started"] == 1
        # The email never travels in a URL: the lookup is a POST.
        res = await root.get("/api/v1/admin/ops/person", params={"email": "asha@mail.example.com"})
        assert res.status_code == 405
