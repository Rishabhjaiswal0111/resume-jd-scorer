"""The openings company list: who may see and change it, add / edit / test / check now,
and the last-read times shown per company. Real Postgres; fake careers sites."""

from typing import Any

import pytest
from httpx import AsyncClient

from app.services import auth_service, openings_service
from tests.conftest import DbContext
from tests.integration.test_openings_api import FakeSites, anonymous, ok, signed_in, sync
from tests.integration.test_openings_api import sites as sites

BASE = "/api/v1/openings/companies"

GLOBEX_FIELDS = {
    "name": "Globex",
    "sector": "FMCG & Consumer Goods",
    "source": "workday",
    "tenant": "globex",
    "pod": "wd5",
    "site": "Ext",
}


async def make_admin(db: DbContext, email: str = "admin@example.com") -> None:
    async with db.sessionmaker() as session:
        await auth_service.upsert_user(
            session, email=email, name="Ada Admin", password="pw-123", role="admin"
        )


@pytest.fixture
async def admin_email(db: DbContext) -> str:
    await make_admin(db)
    return "admin@example.com"


async def test_recruiters_see_the_list_read_only_and_candidates_see_nothing(
    db: DbContext, sites: FakeSites, admin_email: str
) -> None:
    async with signed_in(db, admin_email) as admin:
        await sync(admin)
    async with signed_in(db) as recruiter:  # alice: a recruiter
        listing = ok(await recruiter.get(BASE))
        assert listing["can_edit"] is False
        assert [c["key"] for c in listing["companies"]] == ["acme", "down", "globex"]
        acme = listing["companies"][0]
        assert acme["careers_url"] == "https://job-boards.greenhouse.io/acme"
        assert acme["last"]["status"] == "ok" and acme["last"]["found"] == 2
        assert acme["last"]["trigger"] == "api"
        assert acme["last"]["duration_ms"] >= 0 and acme["avg_duration_ms"] is not None
        assert acme["open_openings"] == 2
        down = listing["companies"][1]
        assert down["last"]["status"] == "failed" and down["last"]["error_code"] == "http_503"
        assert listing["syncs"][0]["duration_ms"] is not None
        assert listing["syncs"][0]["companies"] == 3
        detail = ok(await recruiter.get(f"{BASE}/globex"))
        assert detail["fields"]["tenant"] == "globex" and detail["can_edit"] is False
        assert detail["history"][0]["details"] == 1  # one description read in that sync

        # Every change is admin-only.
        writes = [
            ("POST", BASE, {**GLOBEX_FIELDS, "name": "Initech"}),
            ("PUT", f"{BASE}/globex", GLOBEX_FIELDS),
            ("POST", f"{BASE}/detect", {"url": "https://jobs.lever.co/x"}),
            ("POST", f"{BASE}/test", GLOBEX_FIELDS),
            ("POST", f"{BASE}/globex/check", None),
            ("POST", "/api/v1/openings/sync", None),  # starting a gathering, too
        ]
        for method, path, body in writes:
            res = await recruiter.request(method, path, json=body)
            assert res.status_code == 403, (method, path, res.text)
            assert res.json()["error"]["code"] == "FORBIDDEN"

    async with anonymous(db) as public:  # candidates have no account
        assert (await public.get(BASE)).status_code == 401
        assert (await public.get(f"{BASE}/globex")).status_code == 401
        assert (await public.post(f"{BASE}/test", json=GLOBEX_FIELDS)).status_code == 401

    async with signed_in(db, admin_email) as admin:
        assert ok(await admin.get(BASE))["can_edit"] is True
        me = ok(await admin.get("/api/v1/auth/me"))
        assert me["role"] == "admin"


async def test_admin_adds_tests_edits_turns_off_and_checks_a_company(
    db: DbContext, sites: FakeSites, admin_email: str
) -> None:
    async with signed_in(db, admin_email) as admin:
        # Paste a careers URL: the source and identifiers are filled in.
        found = ok(
            await admin.post(
                f"{BASE}/detect", json={"url": "https://initech.wd5.myworkdayjobs.com/en-US/Jobs"}
            )
        )
        assert found["source"] == "workday"
        assert {k: found["fields"][k] for k in ("tenant", "pod", "site")} == {
            "tenant": "initech",
            "pod": "wd5",
            "site": "Jobs",
        }
        assert found["existing"] is None
        again = ok(
            await admin.post(f"{BASE}/detect", json={"url": "globex.wd5.myworkdayjobs.com/Ext"})
        )
        assert again["existing"] == "globex"
        res = await admin.post(f"{BASE}/detect", json={"url": "not a url"})
        assert res.status_code == 422

        # Test reads the live site without saving.
        tested = ok(await admin.post(f"{BASE}/test", json=GLOBEX_FIELDS))
        assert tested["ok"] and tested["found"] == 1
        assert tested["sample"][0]["title"] == "Assistant Brand Manager"
        failed = ok(
            await admin.post(
                f"{BASE}/test", json={**GLOBEX_FIELDS, "tenant": "nope", "name": "Nope"}
            )
        )
        assert failed["ok"] is False and failed["error_code"] == "http_503"

        # Add: the key comes from the name; missing identifiers are refused.
        bad = await admin.post(BASE, json={**GLOBEX_FIELDS, "name": "Initech", "site": ""})
        assert bad.status_code == 422 and "site" in bad.json()["error"]["message"]
        added = ok(
            await admin.post(
                BASE, json={**GLOBEX_FIELDS, "name": "Initech Ltd", "tenant": "globex"}
            ),
            201,
        )
        assert added["key"] == "initech-ltd"
        assert added["updated_by"] == "adm"  # signed_in() names users by their email
        assert added["last"] is None
        dup = await admin.post(BASE, json={**GLOBEX_FIELDS, "name": "Initech Ltd"})
        assert dup.status_code == 409 and dup.json()["error"]["code"] == "COMPANY_KEY_TAKEN"

        # Check now reads just this company, in the background.
        assert (await admin.post(f"{BASE}/initech-ltd/check")).status_code == 202
        await openings_service.wait_for_background()
        detail = ok(await admin.get(f"{BASE}/initech-ltd"))
        assert detail["last"]["trigger"] == "check" and detail["last"]["found"] == 1
        listing = ok(await admin.get(BASE))
        assert listing["syncs"][0]["company"] == "Initech Ltd"
        # A one-company check doesn't count as the page's "last gathered".
        assert ok(await admin.get("/api/v1/openings"))["sync"] is None

        # Edit: turning a company off hides its openings; its key stays.
        fields: dict[str, Any] = {**detail["fields"], "enabled": False, "notes": "Paused"}
        edited = ok(await admin.put(f"{BASE}/initech-ltd", json=fields))
        assert edited["enabled"] is False and edited["notes"] == "Paused"
        openings = ok(await admin.get("/api/v1/openings"))
        assert all(i["company_key"] != "initech-ltd" for i in openings["items"])
        assert openings["companies_enabled"] == 3

        # Identifiers a source doesn't use are dropped, not stored.
        lever = ok(
            await admin.put(
                f"{BASE}/initech-ltd",
                json={**fields, "source": "lever", "board": "initech", "site": "left-over"},
            )
        )
        assert lever["fields"]["site"] is None and lever["fields"]["board"] == "initech"
        assert lever["careers_url"] == "https://jobs.lever.co/initech"


async def test_company_list_comes_from_the_file_once(
    db: DbContext, sites: FakeSites, admin_email: str
) -> None:
    async with signed_in(db, admin_email) as admin:
        listing = ok(await admin.get(BASE))
        assert len(listing["companies"]) == 3
        acme = ok(await admin.get(f"{BASE}/acme"))
        ok(await admin.put(f"{BASE}/acme", json={**acme["fields"], "name": "Acme Bank India"}))
        # The file is not read again: the edit stays.
        assert ok(await admin.get(f"{BASE}/acme"))["name"] == "Acme Bank India"


async def _role(http: AsyncClient) -> str:
    return str(ok(await http.get("/api/v1/auth/me"))["role"])


async def test_new_users_are_recruiters_and_keep_their_role(db: DbContext) -> None:
    async with signed_in(db, "new@example.com") as http:
        assert await _role(http) == "recruiter"
    await make_admin(db, "new@example.com")
    async with db.sessionmaker() as session:  # resetting a password keeps the role
        await auth_service.upsert_user(
            session, email="new@example.com", name="New", password="pw-123"
        )
    async with signed_in(db, "new@example.com") as http:
        assert await _role(http) == "admin"


async def test_a_company_counts_the_openings_the_openings_list_shows(
    db: DbContext, sites: FakeSites, admin_email: str
) -> None:
    """An opening past its apply-by date is no longer open: neither the company's count
    nor the Openings list includes it, so the two numbers agree."""
    from sqlalchemy import text

    async with signed_in(db, admin_email) as admin:
        await sync(admin)
        async with db.sessionmaker() as session:
            await session.execute(
                text(
                    "UPDATE openings SET closes_at = now() - interval '1 day' WHERE id = "
                    "(SELECT id FROM openings WHERE company_key = 'acme' LIMIT 1)"
                )
            )
            await session.commit()
        acme = next(c for c in ok(await admin.get(BASE))["companies"] if c["key"] == "acme")
        listed = ok(await admin.get("/api/v1/openings", params={"company": "acme"}))
        assert acme["open_openings"] == listed["total"] == 1
