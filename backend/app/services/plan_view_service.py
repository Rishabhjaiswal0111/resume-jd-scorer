"""The plan as people see it, and the Free plan's cuts (docs/adr/0018).

- `my_plan`: a student's (or an institute team's) plan, its meters and what's included.
- `cut_practice` / `cut_portal`: what a plan without the feature sees of practice and
  prep. The full view is built first and then cut here, so there is one place where a
  plan changes what is shown.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import catalog
from app.billing import service as billing
from app.core.errors import FeatureNotInPlanError
from app.db.models import STAFF_ROLES, Organization, Program, UsageEvent, User
from app.schemas.engagement import PortalView
from app.schemas.plans import (
    InstituteOverview,
    MeterView,
    MyPlan,
    PlanOffer,
    StaffMember,
    StudentUsage,
)
from app.schemas.practice import PracticeUpdate, PracticeView

STUDENT_METERS = ("job_added", "open_search")
INSTITUTE_METERS = ("match_check", "publish")


async def my_plan(session: AsyncSession, user: User) -> MyPlan:
    sub = await billing.subscription_for(session, user)
    await session.commit()  # a due change (trial end) is kept
    ents = billing.entitlements(sub)
    org = await session.get(Organization, user.organization_id) if user.organization_id else None
    meters: list[MeterView] = []
    if sub is not None:
        names = INSTITUTE_METERS if sub.organization_id else STUDENT_METERS
        for name in names:
            if user.role == "candidate" and name == "publish":
                continue
            status = await billing.meter_status(session, sub, name)
            view = MeterView(
                meter=name,
                used=status.used,
                limit=status.limit,
                left=status.left,
                resets_at=status.resets_at,
            )
            if sub.organization_id and user.role == "candidate" and name == "match_check":
                view.mine = await billing.used(session, sub, name, user_id=user.id)
                view.my_cap = sub.per_student_cap
            meters.append(view)
    return MyPlan(
        plan=ents.plan_name,
        code=ents.plan_code,
        status=ents.status,
        status_reason=sub.status_reason if sub else None,
        trial_ends_at=sub.trial_ends_at if sub else None,
        period_end=sub.period_end if sub else None,
        institute=org.name if org else None,
        features=ents.features,
        limits={k: v for k, v in ents.limits.items() if k not in ("staff_per_100",)},
        meters=meters,
        email_verified=user.email_verified_at is not None,
        referral_code=user.referral_code if user.organization_id is None else None,
    )


async def _ents(session: AsyncSession, user: User) -> billing.Entitlements:
    return billing.entitlements(await billing.subscription_for(session, user))


async def cut_practice(session: AsyncSession, user: User, view: PracticeView) -> PracticeView:
    """Without practice_all: the first `practice_questions` (the top gaps come first) and
    no notes."""
    ents = await _ents(session, user)
    if ents.has("practice_all"):
        return view
    keep = ents.limit("practice_questions")
    if keep is None:
        keep = 3
    hidden = max(0, len(view.questions) - keep)
    return view.model_copy(
        update={"questions": view.questions[:keep], "locked": hidden, "notes_allowed": False}
    )


async def check_practice_write(
    session: AsyncSession, user: User, view: PracticeView, key: str, body: PracticeUpdate
) -> None:
    """Free: ticks on the questions shown; notes and the locked questions need a plan."""
    ents = await _ents(session, user)
    if ents.has("practice_all"):
        return
    cut = await cut_practice(session, user, view)
    if key not in {q.key for q in cut.questions}:
        raise FeatureNotInPlanError(
            "This question is on Standard", details={"feature": "practice_all"}
        )
    if "notes" in body.model_fields_set and body.notes:
        raise FeatureNotInPlanError("Notes are on Standard", details={"feature": "practice_all"})


async def cut_portal(session: AsyncSession, user: User, view: PortalView) -> PortalView:
    """Without prep_videos: no role or skill videos (company profile and news stay)."""
    ents = await _ents(session, user)
    if ents.has("prep_videos"):
        return view
    pack = view.pack.model_copy(update={"role_videos": [], "topics": []})
    return view.model_copy(update={"pack": pack, "locked": ["videos"]})


async def institute_overview(session: AsyncSession, viewer: User) -> InstituteOverview:
    """The institute's settings page: plan and meters, seats, team, students by use."""
    assert viewer.organization_id is not None  # noqa: S101 - checked by the route
    org = await session.get(Organization, viewer.organization_id)
    assert org is not None  # noqa: S101 - FK
    plan = await my_plan(session, viewer)
    sub = await billing.org_subscription(session, org.id)
    ents = billing.entitlements(sub)
    people = list(
        (
            await session.execute(
                select(User).where(User.organization_id == org.id).order_by(User.name)
            )
        )
        .unique()
        .scalars()
    )
    checks = dict(
        (
            await session.execute(
                select(UsageEvent.user_id, func.sum(UsageEvent.qty))
                .where(
                    UsageEvent.subscription_id == sub.id,
                    UsageEvent.meter == "match_check",
                    UsageEvent.state.in_(billing.COUNTED),
                    UsageEvent.created_at >= sub.period_start,
                )
                .group_by(UsageEvent.user_id)
            )
        ).all()
    )
    programs = dict(
        (
            await session.execute(
                select(Program.id, Program.name).where(Program.organization_id == org.id)
            )
        ).all()
    )
    staff = [
        StaffMember(id=str(u.id), name=u.name, email=u.email, role=u.role)
        for u in people
        if u.role in STAFF_ROLES
    ]
    students = sorted(
        (
            StudentUsage(
                id=str(u.id),
                name=u.name,
                email=u.email,
                program=programs.get(u.program_id) if u.program_id else None,
                checks=int(checks.get(u.id, 0)),
            )
            for u in people
            if u.role == "candidate"
        ),
        key=lambda s: (-s.checks, s.name),
    )
    pool = next((m for m in plan.meters if m.meter == "match_check"), None)
    warning = None
    if pool is not None and pool.limit:
        share = pool.used / pool.limit
        if share >= 1:
            warning = "This month's checks are used"
        elif share >= 0.8:
            warning = f"{round(share * 100)}% of this month's checks used"
    return InstituteOverview(
        name=org.name,
        invite_code=org.invite_code if viewer.role in ("org_admin", "admin") else None,
        plan=plan,
        seats_used=len(students),
        seats=ents.limit("seats") or sub.seats_contracted,
        staff_used=len(staff),
        staff_limit=billing.staff_limit(ents, sub.seats_contracted),
        per_student_cap=sub.per_student_cap,
        staff=staff,
        students=students,
        warning=warning,
    )


async def student_offers(session: AsyncSession, user: User) -> list[PlanOffer]:
    """Free, Standard and Intensive as stored now (trials aren't offered)."""
    current = (await my_plan(session, user)).code
    out = []
    for code in ("student_free", "student_standard", "student_intensive"):
        plan = await billing.plan_by_code(session, code)
        out.append(
            PlanOffer(
                code=plan.code,
                name=plan.name,
                price_paise=catalog.price_for(plan.prices or {}, 1),
                limits=plan.entitlements.get("limits", {}),
                features=plan.entitlements.get("features", {}),
                current=plan.code == current,
            )
        )
    await session.commit()
    return out
