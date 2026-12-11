"""The four demo logins, one per kind of user, each with its own email and password
(docs/demo-accounts.md, "Demo logins"). Dev and staging only: never in production.

They are the one source for the seed (`make demo-plans` creates and fixes them), the
sign-in links (`GET /api/v1/auth/demo-login/{key}`), `scripts/demo-ready.sh` and the
Windows demo app's "Open as" buttons.

Each login opens on its own host (`ops.localhost`, `demo.localhost`, ...): the session
cookie is per host, so all four can stay signed in, side by side, in one browser.
"""

from dataclasses import dataclass

from app.core.config import Settings


@dataclass(frozen=True)
class DemoLogin:
    key: str  # also the host: http://<key>.localhost:5173
    label: str
    email: str
    password: str
    what: str


def logins(settings: Settings) -> tuple[DemoLogin, ...]:
    return (
        DemoLogin(
            "ops",
            "Ops",
            "ops@jdscorer.app",
            "ops-demo-2026",
            "Our team: the admin console (Today, clients, plans, switches), companies, syncs",
        ),
        DemoLogin(
            "demo",
            "Demo team",
            settings.demo_email,
            settings.demo_password.get_secret_value(),
            "A placement cell (Demo Institute): jobs, openings, candidates, analytics",
        ),
        DemoLogin(
            "college",
            "College student",
            "college@demo.jdscorer.app",
            "college-demo-2026",
            "A student of Demo Institute: its published jobs, matches, prep, practice",
        ),
        DemoLogin(
            "student",
            "Individual student",
            "student@demo.jdscorer.app",
            "student-demo-2026",
            "A student on their own Standard plan: own jobs, readiness, fixes, plan",
        ),
    )


def by_key(settings: Settings, key: str) -> DemoLogin | None:
    return next((login for login in logins(settings) if login.key == key), None)


def by_email(settings: Settings, email: str) -> DemoLogin | None:
    return next((login for login in logins(settings) if login.email == email.lower()), None)
