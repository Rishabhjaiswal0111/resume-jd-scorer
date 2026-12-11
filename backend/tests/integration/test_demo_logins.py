"""The four demo logins (app/services/demo_logins.py): listed with whether they work, a
sign-in link per login for the demo app, and neither in production."""

import pytest

from app.services import auth_service, demo_logins
from tests.integration.test_openings_api import ok
from tests.integration.test_prep_api import Env
from tests.integration.test_prep_api import env as env
from tests.integration.test_roles_and_candidates import client, institute

pytestmark = pytest.mark.integration
ROLES = {"ops": ("admin", None), "demo": ("org_admin", "Demo Institute")}


async def test_each_demo_login_signs_in_by_its_link(env: Env) -> None:
    settings = env.db.settings
    async with client(env) as http:
        listed = ok(await http.get("/api/v1/auth/demo-logins"))
        assert [d["key"] for d in listed] == ["ops", "demo", "college", "student"]
        assert len({d["email"] for d in listed}) == 4  # different logins
        assert len({d["password"] for d in listed}) == 4  # each with its own password
        assert not any(d["ready"] for d in listed)  # none made yet

    org = await institute(env, "Demo Institute")
    async with env.db.sessionmaker() as session:
        for login in demo_logins.logins(settings):
            role, in_org = ROLES.get(login.key, ("candidate", "Demo Institute"))
            if login.key == "student":
                in_org = None
            await auth_service.upsert_user(
                session,
                email=login.email,
                name=login.label,
                password=login.password,
                is_demo=True,
                role=role,
                organization_id=org.id if in_org else None,
            )

    for login in demo_logins.logins(settings):
        async with client(env) as http:
            res = await http.get(f"/api/v1/auth/demo-login/{login.key}")
            assert res.status_code == 303 and res.headers["location"] == "/"
            assert settings.session_cookie_name in res.cookies
            me = ok(await http.get("/api/v1/auth/me"))
            assert me["email"] == login.email
    async with client(env) as http:
        assert all(d["ready"] for d in ok(await http.get("/api/v1/auth/demo-logins")))
        assert (await http.get("/api/v1/auth/demo-login/nobody")).status_code == 404
        # A password changed by hand: listed as not ready, and the link refuses.
        async with env.db.sessionmaker() as session:
            await auth_service.upsert_user(
                session, email="ops@jdscorer.app", name="Ops", password="something-else"
            )
        listed = ok(await http.get("/api/v1/auth/demo-logins"))
        assert [d["ready"] for d in listed] == [False, True, True, True]
        assert (await http.get("/api/v1/auth/demo-login/ops")).status_code == 401


async def test_no_demo_logins_in_production(env: Env) -> None:
    before = env.db.settings.app_env
    env.db.settings.app_env = "prod"
    try:
        async with client(env) as http:
            assert (await http.get("/api/v1/auth/demo-logins")).status_code == 404
            assert (await http.get("/api/v1/auth/demo-login/ops")).status_code == 404
    finally:
        env.db.settings.app_env = before
