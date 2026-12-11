"""Who is on which plan, what it allows, and the usage ledger (docs/adr/0018).

How a limit is decided (and how to debug one: `make billing who=<email or institute>`):
1. `subscription_for(user)`: an institute member uses the institute's subscription, a
   student on their own uses theirs, a platform admin outside any institute has none
   (no limits). Due changes happen here first: an ended trial moves on, a finished month
   starts the next period.
2. `entitlements(sub)`: the plan version's features and limits, then the subscription's
   overrides that haven't expired.
3. `hold(...)`: locks the subscription row, counts held + charged events of the meter in
   the period, adds grants, compares with the limit, and writes a `held` event. The same
   `ref` again finds the existing event and charges nothing.
4. The worker settles: `charged` when the score worked, `refunded` when it failed.
Every step logs `billing_*` with the subscription id, meter, used and limit.
"""

import calendar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import catalog
from app.core.errors import (
    EmailNotVerifiedError,
    FeatureNotInPlanError,
    LimitReachedError,
    PlanInactiveError,
)
from app.core.logging import get_logger
from app.db.models import (
    STAFF_ROLES,
    Grant,
    Organization,
    Plan,
    Subscription,
    UsageEvent,
    User,
)

log = get_logger(__name__)

COUNTED = ("held", "charged")
ACTIVE = ("trial", "active")


def now_utc() -> datetime:
    return datetime.now(UTC)


def add_months(moment: datetime, months: int, anchor_day: int | None = None) -> datetime:
    """The same day `months` later, clamped to the month's last day (31 Jan -> 28 Feb)."""
    month = moment.month - 1 + months
    year = moment.year + month // 12
    month = month % 12 + 1
    day = min(anchor_day or moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def month_period(anchor: datetime, at: datetime) -> tuple[datetime, datetime]:
    """The monthly period (from the anchor's day) that contains `at`."""
    months = (at.year - anchor.year) * 12 + at.month - anchor.month
    start = add_months(anchor, months, anchor.day)
    if start > at:
        months -= 1
        start = add_months(anchor, months, anchor.day)
    return start, add_months(anchor, months + 1, anchor.day)


# ---------------------------------------------------------------------- catalogue


async def ensure_catalog(session: AsyncSession) -> None:
    """Write any catalogue plan whose version (catalog.VERSIONS) is newer than every stored
    version of that code. Idempotent. A version made in the admin console that is already
    as new (or newer) wins: the catalogue never overwrites it."""
    have = dict(
        (await session.execute(select(Plan.code, func.max(Plan.version)).group_by(Plan.code))).all()
    )
    for code, (audience, name, is_trial, days, prices, ents) in catalog.CATALOG.items():
        version = catalog.VERSIONS.get(code, 1)
        if have.get(code, 0) >= version:
            continue
        session.add(
            Plan(
                code=code,
                version=version,
                audience=audience,
                name=name,
                is_trial=is_trial,
                trial_days=days,
                prices=prices,
                entitlements=ents,
            )
        )
        log.info("billing_plan_seeded", code=code, version=version)
    await session.flush()


async def plan_by_code(session: AsyncSession, code: str) -> Plan:
    """The newest version of this plan that isn't retired."""
    await ensure_catalog(session)
    plan = (
        await session.execute(
            select(Plan)
            .where(Plan.code == code, Plan.retired_at.is_(None))
            .order_by(Plan.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if plan is None:
        raise LookupError(f"No active version of plan {code}")
    return plan


# ---------------------------------------------------------------------- subscriptions


async def start_subscription(
    session: AsyncSession,
    plan: Plan,
    *,
    organization_id: UUID | None = None,
    user_id: UUID | None = None,
    seats: int | None = None,
    status: str | None = None,
    reason: str | None = None,
    at: datetime | None = None,
) -> Subscription:
    """Put this plan on the holder, ending the current subscription (kept as history).
    The caller commits."""
    at = at or now_utc()
    current = await _current(session, organization_id=organization_id, user_id=user_id)
    keep: dict[str, Any] = {}
    if current is not None:
        keep = {"per_student_cap": current.per_student_cap}
        if seats is None:
            seats = current.seats_contracted
        current.is_current = False
        current.ended_at = at
        await session.flush()
    trial_ends = at + timedelta(days=plan.trial_days) if plan.is_trial and plan.trial_days else None
    period = (at, trial_ends) if trial_ends else month_period(at, at)
    if plan.audience == "institute" and seats is None:
        seats = plan.entitlements.get("limits", {}).get("seats") or 100
    sub = Subscription(
        organization_id=organization_id,
        user_id=user_id,
        plan_id=plan.id,
        is_current=True,
        status=status or ("trial" if plan.is_trial else "active"),
        started_at=at,
        trial_ends_at=trial_ends,
        period_start=period[0],
        period_end=period[1],
        seats_contracted=seats if plan.audience == "institute" else None,
        status_reason=reason,
        overrides={},
        **keep,
    )
    session.add(sub)
    await session.flush()
    await session.refresh(sub, ["plan"])
    log.info(
        "billing_subscription_started",
        subscription_id=str(sub.id),
        plan=f"{plan.code}.v{plan.version}",
        organization_id=str(organization_id) if organization_id else None,
        user_id=str(user_id) if user_id else None,
        status=sub.status,
    )
    return sub


async def _current(
    session: AsyncSession, *, organization_id: UUID | None = None, user_id: UUID | None = None
) -> Subscription | None:
    stmt = select(Subscription).where(Subscription.is_current.is_(True))
    if organization_id is not None:
        stmt = stmt.where(Subscription.organization_id == organization_id)
    else:
        stmt = stmt.where(Subscription.user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def org_subscription(session: AsyncSession, organization_id: UUID) -> Subscription:
    sub = await _current(session, organization_id=organization_id)
    if sub is None:
        # Only the institute migration 0024 made from the shared workspace lacks one.
        plan = await plan_by_code(session, catalog.INSTITUTE_DEFAULT)
        seats = max(100, await seats_used(session, organization_id))
        sub = await start_subscription(
            session,
            plan,
            organization_id=organization_id,
            seats=seats,
            reason="Default for an institute without a plan",
        )
    return await apply_due(session, sub)


async def subscription_for(session: AsyncSession, user: User) -> Subscription | None:
    """The subscription whose limits apply to this account, or None (a platform admin
    outside any institute: no limits). Makes a Free plan for a student without one."""
    if user.organization_id is not None:
        return await org_subscription(session, user.organization_id)
    if user.role != "candidate":
        return None
    sub = await _current(session, user_id=user.id)
    if sub is None:
        plan = await plan_by_code(session, catalog.STUDENT_DEFAULT)
        sub = await start_subscription(session, plan, user_id=user.id)
    return await apply_due(session, sub)


async def apply_due(
    session: AsyncSession, sub: Subscription, at: datetime | None = None
) -> Subscription:
    """Apply what is due now: an ended trial moves on (a student to Free, an institute to
    "ended", read-only), and a finished month starts the next period. Idempotent; the
    caller commits.

    Locks the subscription row first and checks again, so two requests (or a request and
    the upkeep) that find the same trial ended make one change, not two."""
    at = at or now_utc()
    trial_over = sub.status == "trial" and sub.trial_ends_at is not None and at >= sub.trial_ends_at
    month_over = sub.status == "active" and at >= sub.period_end
    if not (trial_over or month_over):
        return sub
    locked = (
        await session.execute(
            select(Subscription)
            .where(Subscription.id == sub.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if not locked.is_current:  # another request moved it on meanwhile
        current = await _current(
            session, organization_id=locked.organization_id, user_id=locked.user_id
        )
        return current if current is not None else locked
    sub = locked
    if sub.status == "trial" and sub.trial_ends_at is not None and at >= sub.trial_ends_at:
        if sub.user_id is not None:
            plan = await plan_by_code(session, catalog.STUDENT_DEFAULT)
            log.info("billing_trial_ended", subscription_id=str(sub.id), to="student_free")
            free = await start_subscription(
                session,
                plan,
                user_id=sub.user_id,
                at=sub.trial_ends_at,
                reason="The 7-day trial ended",
            )
            return await apply_due(session, free, at)  # a late look: roll to this month
        sub.status = "ended"
        sub.status_reason = "The trial ended"
        sub.ended_at = sub.trial_ends_at
        log.info("billing_trial_ended", subscription_id=str(sub.id), to="ended")
        await session.flush()
        return sub
    if sub.status == "active" and at >= sub.period_end:
        sub.period_start, sub.period_end = month_period(sub.started_at, at)
        sub.warned_period_start = None
        log.info(
            "billing_period_rolled",
            subscription_id=str(sub.id),
            period_start=sub.period_start.isoformat(),
        )
        await session.flush()
    return sub


async def seats_used(session: AsyncSession, organization_id: UUID) -> int:
    return int(
        (
            await session.execute(
                select(func.count()).where(
                    User.organization_id == organization_id, User.role == "candidate"
                )
            )
        ).scalar_one()
    )


async def staff_used(session: AsyncSession, organization_id: UUID) -> int:
    return int(
        (
            await session.execute(
                select(func.count()).where(
                    User.organization_id == organization_id, User.role.in_(STAFF_ROLES)
                )
            )
        ).scalar_one()
    )


# ---------------------------------------------------------------------- entitlements


@dataclass
class Entitlements:
    plan_code: str
    plan_name: str
    plan_version: int
    audience: str
    status: str
    features: dict[str, bool] = field(default_factory=dict)
    limits: dict[str, int] = field(default_factory=dict)
    overridden: list[str] = field(default_factory=list)

    def has(self, feature: str) -> bool:
        return bool(self.features.get(feature, False))

    def limit(self, name: str) -> int | None:
        return self.limits.get(name)


UNLIMITED = Entitlements(
    plan_code="platform",
    plan_name="Platform",
    plan_version=0,
    audience="platform",
    status="active",
    features=dict.fromkeys(catalog.FEATURES, True),
)


def entitlements(sub: Subscription | None, at: datetime | None = None) -> Entitlements:
    """Plan features and limits, then this subscription's unexpired overrides."""
    if sub is None:
        return UNLIMITED
    at = at or now_utc()
    plan = sub.plan
    ents = Entitlements(
        plan_code=plan.code,
        plan_name=plan.name,
        plan_version=plan.version,
        audience=plan.audience,
        status=sub.status,
        features=dict(plan.entitlements.get("features", {})),
        limits=dict(plan.entitlements.get("limits", {})),
    )
    for part, target in (("features", ents.features), ("limits", ents.limits)):
        for name, override in (sub.overrides or {}).get(part, {}).items():
            until = override.get("until")
            if until and datetime.fromisoformat(until) <= at:
                continue
            target[name] = override["value"]
            ents.overridden.append(name)
    return ents


def staff_limit(ents: Entitlements, seats: int | None) -> int | None:
    base = ents.limit("staff_base")
    if base is None:
        return None
    return base + (ents.limit("staff_per_100") or 0) * ((seats or 0) // 100)


def require_feature(ents: Entitlements, feature: str, message: str) -> None:
    if not ents.has(feature):
        raise FeatureNotInPlanError(message, details={"feature": feature})


def require_active(sub: Subscription | None) -> None:
    """Changes need a plan in trial or active (reading always works)."""
    if sub is not None and sub.status not in ACTIVE:
        raise PlanInactiveError(
            sub.status_reason or "Your plan isn't active",
            details={"status": sub.status},
        )


def require_verified(user: User, required: bool) -> None:
    if required and user.role == "candidate" and user.email_verified_at is None:
        raise EmailNotVerifiedError("Confirm your email first: enter the code we sent you")


# ---------------------------------------------------------------------- usage


async def used(
    session: AsyncSession,
    sub: Subscription,
    meter: str,
    *,
    user_id: UUID | None = None,
    subject: str | None = None,
    whole_life: bool = False,
) -> int:
    """Held + charged events of this meter in the current period (or ever, for a cap
    that isn't per period, like re-checks of one job)."""
    stmt = select(func.coalesce(func.sum(UsageEvent.qty), 0)).where(
        UsageEvent.subscription_id == sub.id,
        UsageEvent.meter == meter,
        UsageEvent.state.in_(COUNTED),
    )
    if not whole_life:
        stmt = stmt.where(
            UsageEvent.created_at >= sub.period_start, UsageEvent.created_at < sub.period_end
        )
    if user_id is not None:
        stmt = stmt.where(UsageEvent.user_id == user_id)
    if subject is not None:
        stmt = stmt.where(UsageEvent.subject == subject)
    return int((await session.execute(stmt)).scalar_one())


async def granted(session: AsyncSession, sub: Subscription, meter: str, at: datetime) -> int:
    stmt = select(func.coalesce(func.sum(Grant.qty), 0)).where(
        Grant.subscription_id == sub.id,
        Grant.meter == meter,
        Grant.expires_at > at,
        Grant.created_at < sub.period_end,
    )
    return int((await session.execute(stmt)).scalar_one())


async def meter_limit(
    session: AsyncSession, sub: Subscription, ents: Entitlements, meter: str, at: datetime
) -> int | None:
    """The period's limit: the plan's (x seats for a per-student institute meter) plus
    grants. None: no limit."""
    base = ents.limit(meter)
    if base is None:
        return None
    if meter in catalog.PER_STUDENT and sub.organization_id is not None:
        base *= sub.seats_contracted or 0
    return base + await granted(session, sub, meter, at)


@dataclass
class Meter:
    meter: str
    used: int
    limit: int | None
    resets_at: datetime

    @property
    def left(self) -> int | None:
        return None if self.limit is None else max(0, self.limit - self.used)


async def meter_status(session: AsyncSession, sub: Subscription, meter: str) -> Meter:
    ents = entitlements(sub)
    at = now_utc()
    return Meter(
        meter=meter,
        used=await used(session, sub, meter),
        limit=await meter_limit(session, sub, ents, meter, at),
        resets_at=sub.period_end,
    )


async def hold(
    session: AsyncSession,
    sub: Subscription | None,
    *,
    meter: str,
    ref: str,
    user_id: UUID | None,
    subject: str | None = None,
    job_candidate_id: UUID | None = None,
    message: str | None = None,
) -> UsageEvent | None:
    """Count one action, or raise LimitReachedError. Idempotent by `ref`: an event that
    is held or charged is returned as it is (nothing new is counted); a refunded one is
    held again if there is room. None when there's no subscription (no limits).

    Locks the subscription row until the caller's commit, so two requests can't both take
    the last unit. The caller must commit soon (never across a model call, ADR-0007)."""
    if sub is None:
        return None
    require_active(sub)
    locked = (
        await session.execute(
            select(Subscription).where(Subscription.id == sub.id).with_for_update()
        )
    ).scalar_one()
    existing = (
        await session.execute(
            select(UsageEvent).where(
                UsageEvent.subscription_id == sub.id,
                UsageEvent.meter == meter,
                UsageEvent.ref == ref,
            )
        )
    ).scalar_one_or_none()
    if existing is not None and existing.state in COUNTED:
        if job_candidate_id is not None and existing.job_candidate_id is None:
            existing.job_candidate_id = job_candidate_id
        log.info("billing_hold_reused", subscription_id=str(sub.id), meter=meter, ref=ref)
        return existing
    at = now_utc()
    ents = entitlements(locked, at)
    limit = await meter_limit(session, locked, ents, meter, at)
    count = await used(session, locked, meter)
    if limit is not None and count + 1 > limit:
        log.info(
            "billing_limit_reached",
            subscription_id=str(sub.id),
            meter=meter,
            used=count,
            limit=limit,
            ref=ref,
        )
        raise LimitReachedError(
            message or "You've used this month's allowance",
            details={
                "meter": meter,
                "used": count,
                "limit": limit,
                "resets_at": locked.period_end.isoformat(),
                "scope": "plan",
            },
        )
    cap = locked.per_student_cap if meter == "match_check" else None
    if cap is not None and user_id is not None:
        mine = await used(session, locked, meter, user_id=user_id)
        if mine + 1 > cap:
            log.info(
                "billing_limit_reached",
                subscription_id=str(sub.id),
                meter=meter,
                used=mine,
                limit=cap,
                scope="student",
            )
            raise LimitReachedError(
                "You've used your checks for this month",
                details={
                    "meter": meter,
                    "used": mine,
                    "limit": cap,
                    "resets_at": locked.period_end.isoformat(),
                    "scope": "student",
                },
            )
    if existing is not None:  # refunded earlier: count it again
        existing.state = "held"
        existing.settled_at = None
        existing.note = None
        existing.created_at = at  # counts in this period
        if job_candidate_id is not None:
            existing.job_candidate_id = job_candidate_id
        event = existing
    else:
        event = UsageEvent(
            subscription_id=sub.id,
            user_id=user_id,
            meter=meter,
            ref=ref,
            subject=subject,
            qty=1,
            state="held",
            job_candidate_id=job_candidate_id,
            created_at=at,
        )
        session.add(event)
    await session.flush()
    log.info(
        "billing_held",
        subscription_id=str(sub.id),
        meter=meter,
        ref=ref,
        used=count + 1,
        limit=limit,
    )
    return event


async def check_cap(
    session: AsyncSession,
    sub: Subscription | None,
    *,
    meter: str,
    subject: str,
    cap_name: str,
    message: str,
) -> None:
    """A whole-life cap on one subject (e.g. 3 re-checks of one job)."""
    if sub is None:
        return
    cap = entitlements(sub).limit(cap_name)
    if cap is None:
        return
    count = await used(session, sub, meter, subject=subject, whole_life=True)
    if count + 1 > cap:
        raise LimitReachedError(
            message,
            details={
                "meter": meter,
                "used": count,
                "limit": cap,
                "resets_at": None,
                "scope": "job",
            },
        )


async def settle_job_candidate(
    session: AsyncSession, job_candidate_id: UUID, *, ok: bool, note: str | None = None
) -> int:
    """The worker finished scoring: held events of this application become charged
    (ok) or refunded. Returns how many rows changed. The caller commits."""
    result = await session.execute(
        update(UsageEvent)
        .where(UsageEvent.job_candidate_id == job_candidate_id, UsageEvent.state == "held")
        .values(state="charged" if ok else "refunded", settled_at=func.now(), note=note)
    )
    changed = int(getattr(result, "rowcount", 0) or 0)
    if changed:
        log.info(
            "billing_settled",
            job_candidate_id=str(job_candidate_id),
            state="charged" if ok else "refunded",
            rows=changed,
        )
    return changed


async def settle_ref(
    session: AsyncSession, sub_id: UUID, meter: str, ref: str, *, ok: bool, note: str | None
) -> None:
    await session.execute(
        update(UsageEvent)
        .where(
            UsageEvent.subscription_id == sub_id,
            UsageEvent.meter == meter,
            UsageEvent.ref == ref,
            UsageEvent.state == "held",
        )
        .values(state="charged" if ok else "refunded", settled_at=func.now(), note=note)
    )


async def organization(session: AsyncSession, organization_id: UUID) -> Organization:
    org = await session.get(Organization, organization_id)
    assert org is not None  # noqa: S101 - FK
    return org


async def rehold_job_candidates(session: AsyncSession, job_candidate_ids: list[UUID]) -> int:
    """These applications are queued again (a retry): count their refunded events again,
    within the limit. Returns how many were counted again. The caller commits."""
    if not job_candidate_ids:
        return 0
    events = list(
        (
            await session.execute(
                select(UsageEvent)
                .where(
                    UsageEvent.job_candidate_id.in_(job_candidate_ids),
                    UsageEvent.state == "refunded",
                )
                .order_by(UsageEvent.created_at)
            )
        ).scalars()
    )
    done = 0
    for event in events:
        sub = await session.get(Subscription, event.subscription_id)
        if sub is None or not sub.is_current:
            continue
        try:
            await hold(
                session,
                sub,
                meter=event.meter,
                ref=event.ref,
                subject=event.subject,
                user_id=event.user_id,
                job_candidate_id=event.job_candidate_id,
            )
        except (LimitReachedError, PlanInactiveError) as error:
            # One account out of allowance mustn't block the team's retry of a whole job:
            # this score runs uncounted, and the log says so.
            log.info(
                "billing_rehold_skipped",
                usage_event_id=str(event.id),
                meter=event.meter,
                code=error.code,
            )
            continue
        done += 1
    return done


async def ensure_room(
    session: AsyncSession, sub: Subscription | None, *, meter: str, ref: str, message: str
) -> None:
    """Raise LimitReachedError now if `hold` would, without counting anything: for an
    action with slow or committed steps before the count (publishing makes a job first)."""
    if sub is None:
        return
    require_active(sub)
    counted = (
        await session.execute(
            select(UsageEvent.id).where(
                UsageEvent.subscription_id == sub.id,
                UsageEvent.meter == meter,
                UsageEvent.ref == ref,
                UsageEvent.state.in_(COUNTED),
            )
        )
    ).first()
    if counted is not None:
        return
    at = now_utc()
    limit = await meter_limit(session, sub, entitlements(sub, at), meter, at)
    count = await used(session, sub, meter)
    if limit is not None and count + 1 > limit:
        raise LimitReachedError(
            message,
            details={
                "meter": meter,
                "used": count,
                "limit": limit,
                "resets_at": sub.period_end.isoformat(),
                "scope": "plan",
            },
        )
