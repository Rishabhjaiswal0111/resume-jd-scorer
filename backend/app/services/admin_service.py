"""The platform admin console (docs/adr/0018 §10): every client, their plan and usage,
the actions on them, plan versions, platform switches and the numbers.

Rules kept here:
- Every change takes a reason and writes an admin_actions row (institute_service.audit)
  in the same transaction, so the History tab can't miss one.
- Numbers come from the ledgers (usage_events, llm_calls, api_calls, student_searches,
  jsearch_calls), never from a copy, so they can always be rechecked with SQL.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import catalog, controls
from app.billing import service as billing
from app.core.config import Settings
from app.core.errors import NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.db.models import (
    CONTROL_KEYS,
    METERS,
    STAFF_ROLES,
    AdminAction,
    ApiCall,
    Grant,
    JSearchCall,
    LLMCall,
    Organization,
    Plan,
    PlatformControl,
    Program,
    StudentSearch,
    Subscription,
    UsageEvent,
    User,
    UserSession,
)
from app.schemas.admin import (
    ActionInput,
    AdminAnalytics,
    ClientDetail,
    ClientList,
    ClientRow,
    ControlRow,
    CostMonth,
    HistoryRow,
    Lead,
    NewInstitute,
    NewPlanVersion,
    Person,
    PlanRow,
    PoolUse,
    UsageDay,
    WeekTrials,
)
from app.schemas.plans import MeterView
from app.services import institute_service
from app.services.institute_service import audit, subscription_snapshot

log = get_logger(__name__)

MAIN_METER = {"institute": "match_check", "student": "job_added"}
LEAD_MIN_STUDENTS = 1  # colleges shown as leads (the plan's ~20 is the call-them mark)


# ---------------------------------------------------------------------- clients


async def _last_active(session: AsyncSession, user_ids: list[UUID]) -> dict[UUID, datetime]:
    if not user_ids:
        return {}
    rows = await session.execute(
        select(UserSession.user_id, func.max(UserSession.created_at))
        .where(UserSession.user_id.in_(user_ids))
        .group_by(UserSession.user_id)
    )
    return {u: t for u, t in rows.all()}


async def _meters(session: AsyncSession, sub: Subscription) -> list[MeterView]:
    names = ("match_check", "publish") if sub.organization_id else ("job_added", "open_search")
    out = []
    for name in names:
        m = await billing.meter_status(session, sub, name)
        out.append(
            MeterView(meter=name, used=m.used, limit=m.limit, left=m.left, resets_at=m.resets_at)
        )
    return out


async def _row(
    session: AsyncSession,
    sub: Subscription,
    *,
    org: Organization | None,
    user: User | None,
    last_active: datetime | None,
    now: datetime,
) -> ClientRow:
    kind = "institute" if org is not None else "student"
    meters = await _meters(session, sub)
    main = next((m for m in meters if m.meter == MAIN_METER[kind]), None)
    seats_used = await billing.seats_used(session, org.id) if org else None
    days_left = None
    if sub.status == "trial" and sub.trial_ends_at:
        days_left = max(0, (sub.trial_ends_at - now).days)
    return ClientRow(
        kind=kind,
        id=org.id if org else user.id,  # type: ignore[union-attr]
        name=org.name if org else user.name,  # type: ignore[union-attr]
        email=None if org else user.email,  # type: ignore[union-attr]
        college=None if org else user.college,  # type: ignore[union-attr]
        plan=sub.plan.name,
        plan_code=sub.plan.code,
        plan_version=sub.plan.version,
        status=sub.status,
        trial_ends_at=sub.trial_ends_at,
        trial_days_left=days_left,
        seats_used=seats_used,
        seats=(billing.entitlements(sub).limit("seats") or sub.seats_contracted) if org else None,
        main_meter=main,
        at_limit=[m.meter for m in meters if m.limit is not None and m.used >= m.limit],
        last_active=last_active,
        created_at=org.created_at if org else user.created_at,  # type: ignore[union-attr]
    )


async def list_clients(
    session: AsyncSession,
    *,
    kind: str | None = None,
    plan: str | None = None,
    status: str | None = None,
    query: str | None = None,
    trial_ending_days: int | None = None,
    at_limit: bool = False,
    include_free: bool = False,
    limit: int = 200,
) -> ClientList:
    """Institutes and students on their own plans, newest first. Free students are left out
    unless asked (they are most accounts and pay nothing)."""
    now = datetime.now(UTC)
    rows: list[ClientRow] = []
    if kind in (None, "institute"):
        orgs = list((await session.execute(select(Organization))).scalars())
        for org in orgs:
            sub = await billing.org_subscription(session, org.id)
            staff_ids = list(
                (
                    await session.execute(select(User.id).where(User.organization_id == org.id))
                ).scalars()
            )
            last = max((await _last_active(session, staff_ids)).values(), default=None)
            rows.append(await _row(session, sub, org=org, user=None, last_active=last, now=now))
    if kind in (None, "student"):
        stmt = (
            select(Subscription, User)
            .join(User, User.id == Subscription.user_id)
            .where(Subscription.is_current.is_(True))
        )
        if not include_free and plan != catalog.STUDENT_DEFAULT:
            stmt = stmt.where(
                or_(Plan.code != catalog.STUDENT_DEFAULT, Subscription.status != "active")
            ).join(Plan, Plan.id == Subscription.plan_id)
        pairs = (await session.execute(stmt)).unique().all()
        last_by = await _last_active(session, [u.id for _, u in pairs])
        for sub, user in pairs:
            sub = await billing.apply_due(session, sub)
            rows.append(
                await _row(
                    session, sub, org=None, user=user, last_active=last_by.get(user.id), now=now
                )
            )
    await session.commit()  # due changes found on the way are kept

    def keep(r: ClientRow) -> bool:
        if plan and r.plan_code != plan:
            return False
        if status and r.status != status:
            return False
        if query and query.lower() not in f"{r.name} {r.email or ''} {r.college or ''}".lower():
            return False
        if trial_ending_days is not None and (
            r.trial_days_left is None or r.trial_days_left > trial_ending_days
        ):
            return False
        return not (at_limit and not r.at_limit)

    kept = [r for r in rows if keep(r)]
    kept.sort(key=lambda r: r.created_at, reverse=True)
    return ClientList(rows=kept[:limit], total=len(kept))


async def _holder(
    session: AsyncSession, kind: str, client_id: UUID
) -> tuple[Subscription, Organization | None, User | None]:
    if kind == "institute":
        org = await institute_service.get(session, client_id)
        return await billing.org_subscription(session, org.id), org, None
    user = await session.get(User, client_id)
    if user is None or user.role != "candidate" or user.organization_id is not None:
        raise NotFoundError("Student not found")
    sub = await billing.subscription_for(session, user)
    assert sub is not None  # noqa: S101 - a student on their own always has one
    return sub, None, user


async def client_row(session: AsyncSession, kind: str, client_id: UUID) -> ClientRow:
    """One client's list row (due changes applied; the caller commits)."""
    sub, org, user = await _holder(session, kind, client_id)
    if user is not None:
        sub = await billing.apply_due(session, sub)
    last = max(
        (await _last_active(session, await _people_ids(session, org, user))).values(), default=None
    )
    return await _row(session, sub, org=org, user=user, last_active=last, now=datetime.now(UTC))


async def _people_ids(
    session: AsyncSession, org: Organization | None, user: User | None
) -> list[UUID]:
    if org is None:
        return [user.id]  # type: ignore[union-attr]
    return list(
        (await session.execute(select(User.id).where(User.organization_id == org.id))).scalars()
    )


async def usage_days(
    session: AsyncSession, subscription_ids: list[UUID] | None, days: int = 30
) -> list[UsageDay]:
    since = datetime.now(UTC) - timedelta(days=days)
    day = func.date_trunc("day", UsageEvent.created_at)
    stmt = (
        select(day, UsageEvent.meter, func.sum(UsageEvent.qty))
        .where(UsageEvent.created_at >= since, UsageEvent.state.in_(billing.COUNTED))
        .group_by(day, UsageEvent.meter)
        .order_by(day)
    )
    if subscription_ids is not None:
        stmt = stmt.where(UsageEvent.subscription_id.in_(subscription_ids))
    return [
        UsageDay(day=d.date(), meter=m, count=int(c)) for d, m, c in (await session.execute(stmt))
    ]


async def cost_months(
    session: AsyncSession, user_ids: list[UUID], months: int = 3
) -> list[CostMonth]:
    """What this client's accounts made us spend: model calls and cost (llm_calls), YouTube
    units (api_calls) and Open Search credits (student_searches), by month."""
    if not user_ids:
        return []
    since = datetime.now(UTC) - timedelta(days=31 * months)
    out: dict[str, CostMonth] = {}

    def month(key: str) -> CostMonth:
        return out.setdefault(
            key,
            CostMonth(
                month=key, model_calls=0, model_cost_usd=0.0, youtube_units=0, open_search_credits=0
            ),
        )

    m_llm = func.to_char(LLMCall.created_at, "YYYY-MM")
    for key, calls, cost in await session.execute(
        select(m_llm, func.count(), func.coalesce(func.sum(LLMCall.cost_usd), 0))
        .where(LLMCall.user_id.in_(user_ids), LLMCall.created_at >= since)
        .group_by(m_llm)
    ):
        row = month(key)
        row.model_calls, row.model_cost_usd = int(calls), float(cost)
    m_api = func.to_char(ApiCall.created_at, "YYYY-MM")
    for key, units in await session.execute(
        select(m_api, func.coalesce(func.sum(ApiCall.units), 0))
        .where(ApiCall.user_id.in_(user_ids), ApiCall.created_at >= since)
        .group_by(m_api)
    ):
        month(key).youtube_units = int(units)
    m_s = func.to_char(StudentSearch.created_at, "YYYY-MM")
    for key, credits in await session.execute(
        select(m_s, func.coalesce(func.sum(StudentSearch.credits), 0))
        .where(StudentSearch.user_id.in_(user_ids), StudentSearch.created_at >= since)
        .group_by(m_s)
    ):
        month(key).open_search_credits = int(credits)
    return sorted(out.values(), key=lambda c: c.month, reverse=True)


async def history(
    session: AsyncSession,
    *,
    organization_id: UUID | None = None,
    user_id: UUID | None = None,
    limit: int = 100,
) -> list[HistoryRow]:
    actor = select(User.id, User.email).subquery()
    stmt = (
        select(AdminAction, actor.c.email)
        .outerjoin(actor, actor.c.id == AdminAction.actor_id)
        .order_by(AdminAction.created_at.desc())
        .limit(limit)
    )
    if organization_id is not None:
        stmt = stmt.where(AdminAction.organization_id == organization_id)
    if user_id is not None:
        stmt = stmt.where(AdminAction.subject_user_id == user_id)
    return [
        HistoryRow(
            at=a.created_at,
            actor=email,
            action=a.action,
            before=a.before,
            after=a.after,
            reason=a.reason,
        )
        for a, email in await session.execute(stmt)
    ]


def revenue_paise(sub: Subscription, joined: int | None) -> int:
    """Booked this month: a paid plan's price (x joined students for an institute). Trials,
    Free, suspended and ended plans book nothing."""
    if sub.status != "active" or sub.plan.is_trial:
        return 0
    per = catalog.price_for(sub.plan.prices or {}, sub.seats_contracted)
    return per * (joined or 0) if sub.organization_id else per


async def client_detail(session: AsyncSession, kind: str, client_id: UUID) -> ClientDetail:
    sub, org, user = await _holder(session, kind, client_id)
    await session.commit()
    now = datetime.now(UTC)
    people = await _people_ids(session, org, user)
    last = max((await _last_active(session, people)).values(), default=None)
    row = await _row(session, sub, org=org, user=user, last_active=last, now=now)
    ents = billing.entitlements(sub)
    staff: list[Person] = []
    students = programs = 0
    if org is not None:
        accounts = list(
            (await session.execute(select(User).where(User.organization_id == org.id)))
            .unique()
            .scalars()
        )
        last_by = await _last_active(session, [u.id for u in accounts])
        staff = [
            Person(id=u.id, name=u.name, email=u.email, role=u.role, last_active=last_by.get(u.id))
            for u in accounts
            if u.role in STAFF_ROLES
        ]
        students = sum(1 for u in accounts if u.role == "candidate")
        programs = int(
            (
                await session.execute(select(func.count()).where(Program.organization_id == org.id))
            ).scalar_one()
        )
    holder = (
        Subscription.organization_id == org.id
        if org is not None
        else Subscription.user_id == _student(user).id
    )
    subs = list((await session.execute(select(Subscription.id).where(holder))).scalars())
    grants = [
        {
            "meter": g.meter,
            "qty": g.qty,
            "reason": g.reason,
            "expires_at": g.expires_at.isoformat(),
            "created_at": g.created_at.isoformat(),
        }
        for g in (
            await session.execute(
                select(Grant).where(Grant.subscription_id == sub.id).order_by(Grant.created_at)
            )
        ).scalars()
    ]
    return ClientDetail(
        row=row,
        invite_code=org.invite_code if org else None,
        period_start=sub.period_start,
        period_end=sub.period_end,
        meters=await _meters(session, sub),
        features=ents.features,
        limits=ents.limits,
        overrides=sub.overrides or {},
        per_student_cap=sub.per_student_cap,
        staff=staff,
        students=students,
        programs=programs,
        grants=grants,
        usage=await usage_days(session, subs),
        cost=await cost_months(session, people),
        history=await history(
            session,
            organization_id=org.id if org else None,
            user_id=None if org else user.id,  # type: ignore[union-attr]
        ),
        revenue_month_paise=revenue_paise(sub, students if org else None),
    )


async def new_institute(session: AsyncSession, actor: User, body: NewInstitute) -> Organization:
    org = await institute_service.create_institute(
        session,
        actor,
        name=body.name,
        plan_code=body.plan_code,
        seats=body.seats,
        reason=body.reason,
    )
    if body.admin_email:
        await institute_service.add_staff(
            session,
            actor,
            org.id,
            email=body.admin_email,
            name=body.admin_name or body.admin_email.split("@")[0],
            password=body.admin_password or _require("admin_password"),
            role="org_admin",
        )
    return org


def _student(user: User | None) -> User:
    assert user is not None  # noqa: S101 - _holder returns a user when there's no institute
    return user


def _require(name: str) -> Any:
    raise ValidationFailedError(f"Give {name}")


# ---------------------------------------------------------------------- actions


async def act(
    session: AsyncSession, actor: User, kind: str, client_id: UUID, body: ActionInput
) -> ClientDetail:
    """One console action on one client, with its History row, in one transaction."""
    sub, org, user = await _holder(session, kind, client_id)
    before = subscription_snapshot(sub)
    target = {
        "organization_id": org.id if org is not None else None,
        "subject_user_id": None if org is not None else _student(user).id,
    }
    now = datetime.now(UTC)
    action = f"client.{body.action}"
    if body.action == "change_plan":
        plan = await _plan(session, body.plan_code or _require("plan_code"), body.plan_version)
        if plan.audience != ("institute" if org else "student"):
            raise ValidationFailedError("That plan is for the other kind of client")
        sub = await billing.start_subscription(
            session,
            plan,
            organization_id=org.id if org else None,
            user_id=None if org else user.id,  # type: ignore[union-attr]
            seats=body.seats,
            reason=body.reason,
        )
    elif body.action == "start_trial":
        # A fresh trial (default length, or `days`): for someone on Free, whose trial
        # ended, or an institute that ended. Never over a paid plan or a running trial.
        if sub.status == "trial":
            raise ValidationFailedError("Already on a trial: extend it instead")
        if sub.status == "suspended":
            raise ValidationFailedError("Suspended: resume it first")
        if sub.status == "active" and not _is_free(sub):
            raise ValidationFailedError("They're on a paid plan: change the plan instead")
        code = catalog.INSTITUTE_TRIAL if org is not None else catalog.STUDENT_TRIAL
        sub = await billing.start_subscription(
            session,
            await billing.plan_by_code(session, code),
            organization_id=org.id if org else None,
            user_id=None if org else _student(user).id,
            reason=body.reason,
            at=now,
        )
        if body.days:
            sub.trial_ends_at = sub.period_end = now + timedelta(days=body.days)
    elif body.action == "end_trial":
        # Stop a trial now: a student goes to Free, an institute to "ended" (read-only).
        if sub.status != "trial":
            raise ValidationFailedError("It isn't on a trial")
        sub.trial_ends_at = sub.period_end = now
        await session.flush()
        sub = await billing.apply_due(session, sub, now)
    elif body.action == "extend_trial" and org is None and not sub.plan.is_trial:
        # A student whose trial already ended is on Free: a new trial for these days.
        days = body.days or _require("days")
        trial = await billing.plan_by_code(session, catalog.STUDENT_TRIAL)
        sub = await billing.start_subscription(
            session, trial, user_id=_student(user).id, reason=body.reason
        )
        sub.trial_ends_at = sub.period_end = now + timedelta(days=days)
    elif body.action == "extend_trial":
        if sub.status not in ("trial", "ended") or sub.trial_ends_at is None:
            raise ValidationFailedError("Only a trial can be extended")
        days = body.days or _require("days")
        base = max(sub.trial_ends_at, now)
        sub.trial_ends_at = base + timedelta(days=days)
        sub.period_end = sub.trial_ends_at
        sub.status, sub.ended_at, sub.status_reason = "trial", None, None
    elif body.action == "suspend":
        if sub.status not in billing.ACTIVE:
            raise ValidationFailedError("It isn't active")
        sub.status_reason = body.reason
        sub.status = "suspended"
    elif body.action == "resume":
        if sub.status != "suspended":
            raise ValidationFailedError("It isn't suspended")
        # A trial plan goes back to "trial" (ended at once by apply_due if its date passed),
        # never to "active": that would keep the trial's allowances for good.
        sub.status = "trial" if sub.plan.is_trial else "active"
        sub.status_reason = None
        await session.flush()
        sub = await billing.apply_due(session, sub, now)
    elif body.action == "grant":
        meter = _meter(body.meter)
        session.add(
            Grant(
                subscription_id=sub.id,
                meter=meter,
                qty=body.qty or _require("qty"),
                expires_at=sub.period_end,
                reason=body.reason,
                granted_by=actor.id,
            )
        )
    elif body.action == "override":
        name = body.name or _require("name")
        part = "features" if name in catalog.FEATURES else "limits"
        if part == "limits" and name not in (*METERS, *catalog.STATIC_LIMITS):
            raise ValidationFailedError(f"Unknown limit {name}")
        if body.value is None:
            _require("value")
        overrides = dict(sub.overrides or {})
        section = dict(overrides.get(part, {}))
        section[name] = {
            "value": bool(body.value) if part == "features" else int(body.value or 0),
            "until": body.until.isoformat() if body.until else None,
        }
        overrides[part] = section
        sub.overrides = overrides
    elif body.action == "clear_override":
        name = body.name or _require("name")
        overrides = {
            k: dict(v) if isinstance(v, dict) else v for k, v in (sub.overrides or {}).items()
        }
        for part in ("features", "limits"):
            if isinstance(overrides.get(part), dict):
                overrides[part].pop(name, None)
        sub.overrides = overrides
    elif body.action == "reset_usage":
        meter = _meter(body.meter)
        events = (
            await session.execute(
                select(UsageEvent).where(
                    UsageEvent.subscription_id == sub.id,
                    UsageEvent.meter == meter,
                    UsageEvent.state == "charged",
                    UsageEvent.created_at >= sub.period_start,
                )
            )
        ).scalars()
        for event in events:
            event.state, event.settled_at = "refunded", now
            event.note = f"reset by admin: {body.reason}"[:500]
    elif body.action == "set_seats":
        if org is None:
            raise ValidationFailedError("Seats are for institutes")
        sub.seats_contracted = body.seats or _require("seats")
    elif body.action == "set_student_cap":
        # Checks one student may use a month from the institute's pool. Set by our ops
        # team only (not the institute's admin); no cap clears it.
        if org is None:
            raise ValidationFailedError("A per-student cap is for institutes")
        sub.per_student_cap = body.cap
    elif body.action == "add_staff":
        if org is None:
            raise ValidationFailedError("Team accounts are for institutes")
        await institute_service.add_staff(
            session,
            actor,
            org.id,
            email=body.email or _require("email"),
            name=body.staff_name or "",
            password=body.password or _require("password"),
            role=body.role or "recruiter",
        )
        return await client_detail(session, kind, client_id)
    elif body.action == "new_code":
        if org is None:
            raise ValidationFailedError("Invite codes are for institutes")
        await institute_service.new_code(session, actor, org.id)
        return await client_detail(session, kind, client_id)
    await session.flush()
    after = subscription_snapshot(sub)
    extra = {
        k: v
        for k, v in body.model_dump(mode="json").items()
        if v is not None and k not in ("action", "reason", "password")
    }
    await audit(
        session,
        actor,
        action,
        before=before,
        after={**(after or {}), **extra},
        reason=body.reason,
        **target,
    )
    await session.commit()
    return await client_detail(session, kind, client_id)


def _is_free(sub: Subscription) -> bool:
    return sub.plan.code == catalog.STUDENT_DEFAULT


def _meter(name: str | None) -> str:
    if name not in METERS:
        raise ValidationFailedError(f"Pick a meter: {', '.join(METERS)}")
    return name


async def _plan(session: AsyncSession, code: str, version: int | None) -> Plan:
    if version is None:
        return await billing.plan_by_code(session, code)
    plan = (
        await session.execute(select(Plan).where(Plan.code == code, Plan.version == version))
    ).scalar_one_or_none()
    if plan is None:
        raise NotFoundError("Plan version not found")
    return plan


# ---------------------------------------------------------------------- plans


async def list_plans(session: AsyncSession) -> list[PlanRow]:
    await billing.ensure_catalog(session)
    await session.commit()
    counts = dict(
        (
            await session.execute(
                select(Subscription.plan_id, func.count())
                .where(Subscription.is_current.is_(True))
                .group_by(Subscription.plan_id)
            )
        ).all()
    )
    plans = (
        await session.execute(select(Plan).order_by(Plan.audience, Plan.code, Plan.version))
    ).scalars()
    return [
        PlanRow(
            id=p.id,
            code=p.code,
            version=p.version,
            audience=p.audience,
            name=p.name,
            is_trial=p.is_trial,
            trial_days=p.trial_days,
            prices=p.prices or {},
            entitlements=p.entitlements,
            retired=p.retired_at is not None,
            clients=int(counts.get(p.id, 0)),
            created_at=p.created_at,
        )
        for p in plans
    ]


async def new_plan_version(session: AsyncSession, actor: User, body: NewPlanVersion) -> PlanRow:
    newest = (
        await session.execute(
            select(Plan).where(Plan.code == body.code).order_by(Plan.version.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if newest is None:
        raise NotFoundError("Plan not found")
    ents = {
        "features": dict(newest.entitlements.get("features", {})),
        "limits": dict(newest.entitlements.get("limits", {})),
    }
    for name, on in (body.features or {}).items():
        if name not in catalog.FEATURES:
            raise ValidationFailedError(f"Unknown feature {name}")
        ents["features"][name] = on
    for name, value in (body.limits or {}).items():
        if name not in (*METERS, *catalog.STATIC_LIMITS):
            raise ValidationFailedError(f"Unknown limit {name}")
        if value is None:
            ents["limits"].pop(name, None)
        else:
            ents["limits"][name] = value
    plan = Plan(
        code=newest.code,
        version=newest.version + 1,
        audience=newest.audience,
        name=body.name or newest.name,
        is_trial=newest.is_trial,
        trial_days=body.trial_days if body.trial_days is not None else newest.trial_days,
        prices=body.prices if body.prices is not None else newest.prices,
        entitlements=ents,
        created_by=actor.id,
    )
    session.add(plan)
    await session.flush()
    await audit(
        session,
        actor,
        "plan.new_version",
        before={"plan": f"{newest.code}.v{newest.version}"},
        after={"plan": f"{plan.code}.v{plan.version}", "entitlements": ents, "prices": plan.prices},
        reason=body.reason,
    )
    await session.commit()
    return next(p for p in await list_plans(session) if p.id == plan.id)


async def retire_plan(session: AsyncSession, actor: User, plan_id: UUID, reason: str) -> None:
    plan = await session.get(Plan, plan_id)
    if plan is None:
        raise NotFoundError("Plan not found")
    others = (
        await session.execute(
            select(func.count()).where(
                Plan.code == plan.code, Plan.id != plan.id, Plan.retired_at.is_(None)
            )
        )
    ).scalar_one()
    if not others:
        # Sign-ups, trial ends and new institutes start on the newest version of a plan:
        # one must always be left.
        raise ValidationFailedError("Make a new version first: this is the only one left")
    plan.retired_at = datetime.now(UTC)
    await audit(
        session, actor, "plan.retire", after={"plan": f"{plan.code}.v{plan.version}"}, reason=reason
    )
    await session.commit()


async def move_clients(
    session: AsyncSession, actor: User, plan_id: UUID, to_version: int, reason: str
) -> int:
    """Every current client on this plan version moves to another version of the same plan
    (their trial dates, seats and caps are kept). Returns how many moved."""
    source = await session.get(Plan, plan_id)
    if source is None:
        raise NotFoundError("Plan not found")
    target = await _plan(session, source.code, to_version)
    subs = list(
        (
            await session.execute(
                select(Subscription).where(
                    Subscription.plan_id == source.id, Subscription.is_current.is_(True)
                )
            )
        ).scalars()
    )
    for sub in subs:
        sub.plan_id = target.id
    await audit(
        session,
        actor,
        "plan.move_clients",
        before={"plan": f"{source.code}.v{source.version}"},
        after={"plan": f"{target.code}.v{target.version}", "clients": len(subs)},
        reason=reason,
    )
    await session.commit()
    log.info("plan_clients_moved", plan=source.code, to=to_version, clients=len(subs))
    return len(subs)


# ---------------------------------------------------------------------- controls


async def list_controls(session: AsyncSession) -> list[ControlRow]:
    names = dict((await session.execute(select(User.id, User.email))).all())
    out = []
    for key, row in (await controls.states(session)).items():
        out.append(
            ControlRow(
                key=key,
                on=bool(row and row.on),
                reason=row.reason if row else None,
                updated_at=row.updated_at if row else None,
                updated_by=names.get(row.updated_by) if row and row.updated_by else None,
            )
        )
    return out


async def set_control(
    session: AsyncSession, actor: User, key: str, on: bool, reason: str
) -> list[ControlRow]:
    if key not in CONTROL_KEYS:
        raise NotFoundError("No such switch")
    row = (
        await session.execute(select(PlatformControl).where(PlatformControl.key == key))
    ).scalar_one_or_none()
    before = {"on": bool(row and row.on)}
    if row is None:
        row = PlatformControl(key=key)
        session.add(row)
    row.on, row.reason, row.updated_by = on, reason, actor.id
    await audit(session, actor, f"control.{key}", before=before, after={"on": on}, reason=reason)
    await session.commit()
    return await list_controls(session)


# ---------------------------------------------------------------------- analytics


async def analytics(session: AsyncSession, settings: Settings) -> AdminAnalytics:
    """The console's numbers. Each one is a direct query on a ledger, so it can be
    rechecked with SQL (docs/plan-plans-limits-admin-console.md, Phase 5)."""
    now = datetime.now(UTC)
    clients = await list_clients(session, include_free=True, limit=100000)
    revenue = 0
    cost_rows: list[dict[str, Any]] = []
    paying_students = paying_institutes = trial_students = trial_institutes = 0
    for row in clients.rows:
        sub, org, user = await _holder(session, row.kind, row.id)
        booked = revenue_paise(sub, row.seats_used)
        revenue += booked
        paid = booked > 0
        if row.kind == "institute":
            paying_institutes += paid
            trial_institutes += row.status == "trial"
        else:
            paying_students += paid
            trial_students += row.status == "trial"
        if paid or row.kind == "institute":
            month = now.strftime("%Y-%m")
            costs = await cost_months(session, await _people_ids(session, org, user), months=1)
            this = next((c for c in costs if c.month == month), None)
            cost_rows.append(
                {
                    "kind": row.kind,
                    "id": str(row.id),
                    "name": row.name,
                    "cost_usd": round(this.model_cost_usd, 4) if this else 0.0,
                    "youtube_units": this.youtube_units if this else 0,
                    "open_search_credits": this.open_search_credits if this else 0,
                    "revenue_paise": booked,
                }
            )
    day_ago, week_ago = now - timedelta(days=1), now - timedelta(days=7)

    async def active(since: datetime) -> int:
        sessions = select(UserSession.user_id).where(UserSession.created_at >= since)
        events = select(UsageEvent.user_id).where(UsageEvent.created_at >= since)
        stmt = select(func.count(func.distinct(User.id))).where(
            or_(User.id.in_(sessions), User.id.in_(events))
        )
        return int((await session.execute(stmt)).scalar_one())

    # Trials by the week they started; converted = the holder is on a paid plan now.
    week = func.date_trunc("week", Subscription.started_at)
    trial_subs = (
        await session.execute(
            select(Subscription, week)
            .join(Plan, Plan.id == Subscription.plan_id)
            .where(Plan.is_trial.is_(True), Subscription.started_at >= now - timedelta(weeks=8))
        )
    ).all()
    paid_now = set()
    for sub, holder_user in (
        await session.execute(
            select(Subscription, Subscription.user_id)
            .join(Plan, Plan.id == Subscription.plan_id)
            .where(
                Subscription.is_current.is_(True),
                Plan.is_trial.is_(False),
                Plan.code.notin_([catalog.STUDENT_DEFAULT]),
                Subscription.status == "active",
            )
        )
    ).all():
        paid_now.add(sub.organization_id or holder_user)
    weeks: dict[date, list[int]] = defaultdict(lambda: [0, 0])
    for sub, started_week in trial_subs:
        cell = weeks[started_week.date()]
        cell[0] += 1
        cell[1] += (sub.organization_id or sub.user_id) in paid_now
    platform_credits = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(JSearchCall.credits), 0)).where(
                    JSearchCall.created_at
                    >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0),
                    JSearchCall.feed_key != "students",
                )
            )
        ).scalar_one()
    )
    student_credits = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(StudentSearch.credits), 0)).where(
                    StudentSearch.created_at
                    >= now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                )
            )
        ).scalar_one()
    )
    lead_rows = (
        await session.execute(
            select(func.lower(func.trim(User.college)), func.min(User.college), func.count())
            .where(
                User.role == "candidate",
                User.organization_id.is_(None),
                User.college.is_not(None),
                func.trim(User.college) != "",
            )
            .group_by(func.lower(func.trim(User.college)))
            .having(func.count() >= LEAD_MIN_STUDENTS)
            .order_by(func.count().desc())
            .limit(20)
        )
    ).all()
    paying_ids = {
        r.id
        for r in clients.rows
        if r.kind == "student"
        and r.plan_code not in (catalog.STUDENT_DEFAULT, catalog.STUDENT_TRIAL)
    }
    leads = []
    for key, shown, count in lead_rows:
        ids = (
            await session.execute(
                select(User.id).where(
                    func.lower(func.trim(User.college)) == key, User.organization_id.is_(None)
                )
            )
        ).scalars()
        leads.append(
            Lead(college=shown, students=int(count), paying=sum(1 for i in ids if i in paying_ids))
        )
    return AdminAnalytics(
        revenue_month_paise=revenue,
        paying_students=paying_students,
        paying_institutes=paying_institutes,
        trial_students=trial_students,
        trial_institutes=trial_institutes,
        active_day=await active(day_ago),
        active_week=await active(week_ago),
        trials=[WeekTrials(week=w, started=s, converted=c) for w, (s, c) in sorted(weeks.items())],
        usage=await usage_days(session, None),
        at_limit=[r for r in clients.rows if r.at_limit],
        cost=sorted(cost_rows, key=lambda r: -r["cost_usd"]),
        open_search=[
            PoolUse(
                pool="platform_feed",
                credits=platform_credits,
                limit=settings.jsearch_monthly_credits,
            ),
            PoolUse(
                pool="students",
                credits=student_credits,
                limit=settings.student_search_monthly_credits,
            ),
        ],
        leads=leads,
    )
