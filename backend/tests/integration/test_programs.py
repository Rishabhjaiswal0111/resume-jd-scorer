"""Programmes candidates belong to (docs/adr/0015): a list the team keeps; a candidate
picks one at sign-up; it can't be removed while students belong to it."""

import uuid

import pytest

from tests.integration.test_openings_api import ok
from tests.integration.test_prep_api import Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import client, team

pytestmark = pytest.mark.integration


def signup(program_id: str | None = None) -> dict[str, str | None]:
    return {
        "name": "Dev Shah",
        "email": f"dev{uuid.uuid4().hex[:6]}@students.example.com",
        "password": "secret-123",
        "program_id": program_id,
    }


async def test_team_keeps_the_list_and_candidates_pick_from_it(env: Env) -> None:
    async with team(env, "rita@example.com", "recruiter") as rita, client(env) as anon:
        # Empty list: sign-up still works (a new install), without a programme.
        first = ok(await anon.post("/api/v1/auth/signup", json=signup()), 201)
        assert first["role"] == "candidate"

        mba = ok(
            await rita.post("/api/v1/programs", json={"name": "  MBA 2027 ·  Marketing "}), 201
        )
        assert mba["name"] == "MBA 2027 · Marketing"  # spacing tidied
        dup = await rita.post("/api/v1/programs", json={"name": "mba 2027 · marketing"})
        assert dup.status_code == 409 and dup.json()["error"]["code"] == "PROGRAM_EXISTS"
        pgdm = ok(await rita.post("/api/v1/programs", json={"name": "PGDM 2027"}), 201)
        assert [p["name"] for p in ok(await anon.get("/api/v1/programs"))] == [
            "MBA 2027 · Marketing",
            "PGDM 2027",
        ]

    async with client(env) as dev:
        # With a list: a programme is required, and it must be one on the list.
        res = await dev.post("/api/v1/auth/signup", json=signup())
        assert res.status_code == 422
        res = await dev.post("/api/v1/auth/signup", json=signup(str(uuid.uuid4())))
        assert res.status_code == 404
        ok(await dev.post("/api/v1/auth/signup", json=signup(mba["id"])), 201)
        profile = ok(await dev.get("/api/v1/me/profile"))
        assert (profile["program_id"], profile["program"]) == (mba["id"], "MBA 2027 · Marketing")
        # Candidates can't change the list.
        assert (await dev.post("/api/v1/programs", json={"name": "X"})).status_code == 403
        assert (await dev.delete(f"/api/v1/programs/{pgdm['id']}")).status_code == 403
        # ...but can move themselves to another programme.
        moved = ok(await dev.patch("/api/v1/me/profile", json={"program_id": pgdm["id"]}))
        assert moved["program"] == "PGDM 2027"

    async with team(env, "rita@example.com", "recruiter") as rita:
        renamed = ok(
            await rita.patch(f"/api/v1/programs/{pgdm['id']}", json={"name": "PGDM 2027 · Finance"})
        )
        assert renamed["name"] == "PGDM 2027 · Finance"
        # A rename shows everywhere at once (one list, not copied text).
        rows = ok(await rita.get("/api/v1/analytics"))["candidates"]
        assert "PGDM 2027 · Finance" in {r["program"] for r in rows}
        # In use: can't be removed. Empty: can.
        res = await rita.delete(f"/api/v1/programs/{pgdm['id']}")
        assert res.status_code == 409 and res.json()["error"]["code"] == "PROGRAM_IN_USE"
        assert (await rita.delete(f"/api/v1/programs/{mba['id']}")).status_code == 204
