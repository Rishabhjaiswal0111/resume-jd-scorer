"""`make demo-plans`: demo data for institutes, plans and the admin console (ADR-0018/0019).

Run after `make demo` and `make demo-candidates`. It goes through the real services, so
every number on screen comes from the real ledgers. Safe to run again: it only adds what
is missing. Scores and fixes are written by the worker (in manual LLM mode, `make
answerer` answers them); run it again once they're done to ask for the fixes.

Accounts (password: the demo password):
- The four demo logins (app/services/demo_logins.py), each with its own password:
  ops@jdscorer.app (the platform admin, once admin@jdscorer.app), demo@jdscorer.app
  (Demo Institute's admin, no longer the platform admin), college@demo.jdscorer.app
  (a Demo Institute student) and student@demo.jdscorer.app (own Standard plan).
- Institutes: Hill College of Management (Trial, day 22 of 30, 3 students, 30 checks
  per student set from the console),
  Coastal Business School (Intensive, 200 seats). Each has an admin
  (head@hill.demo.jdscorer.app, head@coastal.demo.jdscorer.app).
- Students on their own plans: Meera (Free, 10 companies followed, 2 jobs), Arjun (Trial,
  invited by Meera, 2 jobs), Kavya (Standard, set in the console, 2 jobs, fixes,
  tracker), Rohan (signed up, email not confirmed yet).
- A 14-day trial offer for nisha@demo.jdscorer.app, who has no account (the ops tab).
The resumes are synthetic, from the eval corpus, already used by the demo candidates.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import service as billing
from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.db.models import (
    AdminAction,
    CandidateResume,
    Document,
    Job,
    Opening,
    Organization,
    Program,
    Subscription,
    TrialOffer,
    User,
)
from app.schemas.admin import ActionInput, OpsTrialInput
from app.schemas.me import AddJobInput
from app.services import (
    admin_service,
    applicant_service,
    auth_service,
    demo_candidates,
    demo_logins,
    demo_service,
    institute_service,
    ops_service,
    program_service,
    resume_fix_service,
    student_service,
    verify_service,
)
from app.services.applicant_service import new_referral_code
from app.services.scoring_service import PdfInput
from app.storage.base import Storage

log = get_logger(__name__)

DOMAIN = "demo.jdscorer.app"
OLD_ADMIN_EMAIL = "admin@jdscorer.app"  # renamed to the ops login (11 Dec)
OFFER_EMAIL = f"nisha@{DOMAIN}"  # no account: a trial offer (ADR-0020)
# (opening title, company) pairs: open demo jobs; resumes by their corpus file name.
STUDENTS = {
    "meera": (
        "Meera Iyer",
        "free",
        "Symbiosis Institute of Business Management",
        "cv_082_management_consultant_mid.pdf",
        [
            ("Business Analyst (Consulting)", "Foxglove Pharma"),
            ("Business Operations Analyst", "Ironleaf Foods"),
        ],
    ),
    "arjun": (
        "Arjun Mehta",
        "trial",
        "Symbiosis Institute of Business Management",
        "cv_087_strategy_bizops_junior.pdf",
        [
            ("Business Analyst (Consulting)", "Foxglove Pharma"),
            ("Business Operations Analyst", "Ironleaf Foods"),
        ],
    ),
    "kavya": (
        "Kavya Rao",
        "standard",
        "Christ University",
        "cv_062_supply_chain_mid.pdf",
        [
            ("Assistant Manager - Unit Supply Chain", "Diageo"),
            ("Assistant Brand Manager", "Ironleaf Foods"),
        ],
    ),
    "rohan": ("Rohan Das", "unverified", "Christ University", None, []),
    # The "Individual student" demo login (demo_logins): its own password, its own resume.
    "student": (
        "Dev Malhotra",
        "standard",
        "NMIMS Mumbai",
        "cv_061_supply_chain_strong.pdf",
        [
            ("Assistant Manager - Unit Supply Chain", "Diageo"),
            ("Business Operations Analyst", "Ironleaf Foods"),
        ],
    ),
}
# The "College student" demo login: a student of Demo Institute (the demo team's).
COLLEGE_STUDENT = ("Riya Menon", "MBA 2027 · Marketing", "cv_038_digital_marketing_mid.pdf")
COLLEGE_JOBS = (
    ("Assistant Brand Manager", "Ironleaf Foods"),
    ("Business Operations Analyst", "Ironleaf Foods"),
)
INSTITUTES = {
    "hill": (
        "Hill College of Management",
        "institute_trial",
        50,
        ["PGDM 2027 · Marketing", "PGDM 2027 · Finance"],
        ["Neha Kulkarni", "Aditya Bose", "Farah Sheikh"],
    ),
    "coastal": ("Coastal Business School", "institute_intensive", 200, ["MBA 2027"], []),
}


@dataclass
class Summary:
    created: list[str] = field(default_factory=list)
    jobs_added: int = 0
    waiting: int = 0  # jobs not scored yet: run again once they are
    fixes_asked: int = 0


async def _user(
    session: AsyncSession,
    email: str,
    name: str,
    password: str,
    *,
    role: str,
    org: UUID | None = None,
    verified: bool = True,
    college: str | None = None,
) -> tuple[User, bool]:
    found = await auth_service.get_user_by_email(session, email)
    if found is not None:
        return found, False
    user = await auth_service.upsert_user(
        session,
        email=email,
        name=name,
        password=password,
        is_demo=True,
        role=role,
        organization_id=org,
    )
    user.college = college
    if role == "candidate":
        user.referral_code = new_referral_code()
    if not verified:
        user.email_verified_at = None
    await session.commit()
    return user, True


async def _institute(
    session: AsyncSession, admin: User, key: str, password: str, summary: Summary
) -> Organization:
    name, plan, seats, programs, students = INSTITUTES[key]
    org = (
        await session.execute(select(Organization).where(Organization.name == name))
    ).scalar_one_or_none()
    if org is None:
        org = await institute_service.create_institute(
            session, admin, name=name, plan_code=plan, seats=seats, reason="Demo data"
        )
        summary.created.append(name)
    head = f"head@{key}.{DOMAIN}"
    if await auth_service.get_user_by_email(session, head) is None:
        await institute_service.add_staff(
            session,
            admin,
            org.id,
            email=head,
            name=f"{name.split()[0]} Placement Head",
            password=password,
            role="org_admin",
        )
        summary.created.append(head)
    for program in programs:
        await program_service.find_or_create(session, program, org.id)
    await session.commit()
    first = (
        (await session.execute(select(Program.id).where(Program.organization_id == org.id)))
        .scalars()
        .first()
    )
    for person in students:
        email = f"{person.split()[0].lower()}@{key}.{DOMAIN}"
        user, made = await _user(session, email, person, password, role="candidate", org=org.id)
        if made:
            user.program_id = first
            await session.commit()
    return org


async def _resume(
    session: AsyncSession, storage: Storage, settings: Settings, user: User, filename: str
) -> None:
    """The corpus resume (already stored by `make demo-candidates`) in the user's library."""
    doc = (
        await session.execute(
            select(Document)
            .where(Document.kind == "resume", Document.original_filename == filename)
            .order_by(Document.created_at)
            .limit(1)
        )
    ).scalar_one_or_none()
    if doc is None:  # not one of the demo candidates' resumes: upload it like a student
        mine = await applicant_service.my_resumes(session, storage, user)
        if not mine:
            path = demo_candidates.CORPUS / "resumes" / filename
            await applicant_service.add_resume(
                session,
                storage,
                settings,
                user,
                PdfInput(path.name, path.read_bytes()),
                make_default=True,
            )
        return
    await session.execute(
        insert(CandidateResume)
        .values(user_id=user.id, document_id=doc.id)
        .on_conflict_do_nothing(constraint="uq_candidate_resumes_user_id_document_id")
    )
    if user.resume_document_id is None:
        user.resume_document_id = doc.id
    await session.commit()


async def _opening(session: AsyncSession, title: str, company: str) -> Opening | None:
    return (
        await session.execute(
            select(Opening)
            .where(Opening.title == title, Opening.company == company, Opening.closed_at.is_(None))
            .order_by(Opening.posted_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _once(session: AsyncSession, action: str, target: dict[str, UUID]) -> bool:
    """True if this console action was already recorded for the target."""
    stmt = select(func.count()).where(AdminAction.action == action)
    if "organization_id" in target:
        stmt = stmt.where(AdminAction.organization_id == target["organization_id"])
    else:
        stmt = stmt.where(AdminAction.subject_user_id == target["subject_user_id"])
    return bool((await session.execute(stmt)).scalar_one())


async def seed(session: AsyncSession, storage: Storage, settings: Settings) -> Summary:
    summary = Summary()
    password = settings.demo_password.get_secret_value()
    ops = demo_logins.by_key(settings, "ops")
    assert ops is not None  # noqa: S101 - one of the four
    await _rename(session, OLD_ADMIN_EMAIL, ops.email)
    admin, made = await _user(session, ops.email, "Ops Team", ops.password, role="admin")
    if made:
        summary.created.append(ops.email)

    # ---------------------------------------------------------------- institutes
    hill = await _institute(session, admin, "hill", password, summary)
    await _institute(session, admin, "coastal", password, summary)
    sub = await billing.org_subscription(session, hill.id)
    if sub.status == "trial" and sub.started_at > datetime.now(UTC) - timedelta(days=21):
        # Day 22 of 30: the console's "trial ending" view has something in it.
        start = datetime.now(UTC) - timedelta(days=22)
        await session.execute(
            update(Subscription)
            .where(Subscription.id == sub.id)
            .values(
                started_at=start,
                period_start=start,
                trial_ends_at=start + timedelta(days=30),
                period_end=start + timedelta(days=30),
            )
        )
        await session.commit()
    if not await _once(session, "client.grant", {"organization_id": hill.id}):
        await admin_service.act(
            session,
            admin,
            "institute",
            hill.id,
            ActionInput(
                action="grant",
                meter="match_check",
                qty=100,
                reason="Demo: extra checks for the placement week",
            ),
        )

    if not await _once(session, "client.set_student_cap", {"organization_id": hill.id}):
        # Set by our ops team (an institute's admin can't): no student uses more than this.
        await admin_service.act(
            session,
            admin,
            "institute",
            hill.id,
            ActionInput(
                action="set_student_cap",
                cap=30,
                reason="Demo: the placement cell asked for 30 checks each",
            ),
        )

    # ---------------------------------------------------------------- ops: a trial offer
    # Someone met at a college fair who hasn't signed up: the Today tab shows the offer, and
    # it becomes a 14-day trial if that email signs up (ADR-0020). Made through the ops tab's
    # own service, so its History row is real.
    have_offer = (
        await session.execute(select(TrialOffer.id).where(TrialOffer.email == OFFER_EMAIL))
    ).first()
    if have_offer is None:
        await ops_service.trial(
            session,
            admin,
            OpsTrialInput(
                email=OFFER_EMAIL,
                action="start",
                days=14,
                reason="Demo: met at the Hill College placement fair",
            ),
        )
        summary.created.append(f"trial offer for {OFFER_EMAIL}")

    # ---------------------------------------------------------------- students on their own
    users: dict[str, User] = {}
    for key, (name, plan, college, resume, jobs) in STUDENTS.items():
        email = f"{key}@{DOMAIN}"
        login = demo_logins.by_email(settings, email)
        user, made = await _user(
            session,
            email,
            name,
            login.password if login else password,
            role="candidate",
            verified=plan != "unverified",
            college=college,
        )
        users[key] = user
        if made:
            summary.created.append(email)
            if key == "arjun":  # invited by Meera: both get 2 more jobs
                user.referred_by = users["meera"].id
            if plan == "free":
                await billing.subscription_for(session, user)
            elif plan in ("trial", "standard"):
                await verify_service.on_verified(session, settings, user)
            await session.commit()
        if plan == "standard" and not await _once(
            session, "client.change_plan", {"subject_user_id": user.id}
        ):
            await admin_service.act(
                session,
                admin,
                "student",
                user.id,
                ActionInput(
                    action="change_plan",
                    plan_code="student_standard",
                    reason="Demo: paid offline by UPI",
                ),
            )
        if resume is None:
            continue
        await _resume(session, storage, settings, user, resume)
        if key == "meera":
            follows = await student_service.follows(session, user)
            if not follows.followed:
                await student_service.set_follows(
                    session, user, [c.key for c in follows.companies[:10]]
                )
        for title, company in jobs:
            opening = await _opening(session, title, company)
            if opening is None:
                log.warning("demo_plans_opening_missing", title=title, company=company)
                continue
            have = (
                await session.execute(
                    select(Job.id).where(Job.owner_id == user.id, Job.opening_id == opening.id)
                )
            ).first()
            if have is None:
                await student_service.add_job(
                    session, storage, settings, user, AddJobInput(opening_id=opening.id)
                )
                summary.jobs_added += 1

    # ---------------------------------------------------------------- once scored
    for key, status in (("kavya", "interview"), ("meera", "applied"), ("student", "applied")):
        user = users[key]
        tracked = await student_service.tracked(session, settings, user)
        for n, job in enumerate(tracked.jobs):
            if job.match is None or job.match.status != "scored":
                summary.waiting += 1
                continue
            _, jc, owned = await student_service.own_application(session, user, job.job_id)
            if n == 0 and jc.tracker_status != status:
                await student_service.set_tracker(session, user, jc, status)
            # The Diageo job (added first): its resume fixes.
            if key in ("kavya", "student") and n == len(tracked.jobs) - 1:
                view = await resume_fix_service.view(session, user, jc, owned)
                if view.status == "none":
                    await resume_fix_service.request(session, user, jc, owned)
                    summary.fixes_asked += 1
    for key in ("arjun",):
        for job in (await student_service.tracked(session, settings, users[key])).jobs:
            if job.match is None or job.match.status != "scored":
                summary.waiting += 1
    await _college_student(session, storage, settings, summary)
    await _check_logins(session, settings)
    log.info("demo_plans_seeded", **summary.__dict__)
    return summary


async def _college_student(
    session: AsyncSession, storage: Storage, settings: Settings, summary: Summary
) -> None:
    """The "College student" demo login: Demo Institute, a programme, a resume and a match
    on two of the jobs the demo team published (scored by the worker)."""
    login = demo_logins.by_key(settings, "college")
    assert login is not None  # noqa: S101 - one of the four
    org = await demo_service.demo_institute(session)
    name, programme, resume = COLLEGE_STUDENT
    user, made = await _user(
        session, login.email, name, login.password, role="candidate", org=org.id
    )
    if made:
        summary.created.append(login.email)
    if user.program_id is None:
        user.program_id = (await program_service.find_or_create(session, programme, org.id)).id
        await session.commit()
    await _resume(session, storage, settings, user, resume)
    # From the jobs this student sees (the ones Demo Institute published), as on the page.
    seen = (await applicant_service.my_jobs(session, settings, user)).jobs
    for title, company in COLLEGE_JOBS:
        job = next((j for j in seen if j.title == title and j.company == company), None)
        if job is None:
            log.warning("demo_plans_opening_missing", title=title, company=company)
            continue
        if job.match is not None and job.match.status != "failed":
            if job.match.status != "scored":
                summary.waiting += 1
            continue
        await applicant_service.check_match(session, storage, settings, user, job.id)
        summary.jobs_added += 1


async def _check_logins(session: AsyncSession, settings: Settings) -> None:
    """Every demo login has its documented password, and the demo team is a placement
    cell's admin (not the platform admin): runs last, so it also fixes older data."""
    for login in demo_logins.logins(settings):
        user = await auth_service.get_user_by_email(session, login.email)
        if user is None:
            log.warning("demo_login_missing", key=login.key)
            continue
        if not verify_password(login.password, user.password_hash):
            user.password_hash = hash_password(login.password)
        if login.key == "demo" and user.role == "admin":
            user.role = "org_admin"
    await session.commit()


async def _rename(session: AsyncSession, old: str, new: str) -> None:
    """Keep an account (and its history) under a new email."""
    if await auth_service.get_user_by_email(session, new) is not None:
        return
    user = await auth_service.get_user_by_email(session, old)
    if user is not None:
        user.email = new
        await session.commit()
        log.info("demo_login_renamed", old=old, new=new)
