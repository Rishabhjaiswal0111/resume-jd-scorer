"""The ops tab of the admin console (docs/adr/0020): look anyone up by email, start /
extend / stop a trial for any email, and the day-by-day numbers.

Rules kept here:
- A trial action goes through admin_service.act (the same checks and History row as the
  client page), except for an email with no account: that gets a trial offer, used when
  the email signs up and confirms it (verify_service.on_verified).
- A student who joined with an institute code gets access from the institute, so a trial
  on their email is refused with a note; an institute's team account acts on the institute.
- Days are counted in `settings.ops_timezone` (India by default), straight from the
  ledgers, so every number can be rechecked with SQL.
"""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.billing import catalog
from app.billing import service as billing
from app.core.config import Settings
from app.core.errors import ValidationFailedError
from app.core.logging import get_logger
from app.db.models import (
    STAFF_ROLES,
    Job,
    LLMCall,
    Organization,
    OutboundEmail,
    Plan,
    Subscription,
    TrialOffer,
    UsageEvent,
    User,
    UserSession,
)
from app.schemas.admin import (
    ActionInput,
    ClientRow,
    OpsAccount,
    OpsDaily,
    OpsDay,
    OpsEmail,
    OpsOffer,
    OpsPerson,
    OpsTrialInput,
    UsageDay,
)
from app.services import admin_service, verify_service
from app.services.institute_service import audit

log = get_logger(__name__)

OFFER_VALID_DAYS = 30  # an offer nobody signs up for lapses after this
MAX_TRIAL_DAYS = 90
ENDING_SOON_DAYS = 3
NEW_CLIENT_DAYS = 7
UNVERIFIED_DAYS = 14
ACTION = {"start": "start_trial", "extend": "extend_trial", "end": "end_trial"}


def _clean(email: str) -> str:
    email = email.strip().lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise ValidationFailedError("Give a full email address")
    return email


# ---------------------------------------------------------------------- lookup


async def _account(session: AsyncSession, user: User, org: Organization | None) -> OpsAccount:
    last = (
        await session.execute(
            select(func.max(UserSession.created_at)).where(UserSession.user_id == user.id)
        )
    ).scalar_one()
    return OpsAccount(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        verified=user.email_verified_at is not None,
        college=user.college,
        institute_id=org.id if org else None,
        institute=org.name if org else None,
        created_at=user.created_at,
        last_active=last,
    )


async def _person_usage(session: AsyncSession, user_id: UUID, days: int = 30) -> list[UsageDay]:
    day = func.date_trunc("day", UsageEvent.created_at)
    stmt = (
        select(day, UsageEvent.meter, func.sum(UsageEvent.qty))
        .where(
            UsageEvent.user_id == user_id,
            UsageEvent.created_at >= datetime.now(UTC) - timedelta(days=days),
            UsageEvent.state.in_(billing.COUNTED),
        )
        .group_by(day, UsageEvent.meter)
        .order_by(day)
    )
    return [
        UsageDay(day=d.date(), meter=m, count=int(c)) for d, m, c in (await session.execute(stmt))
    ]


async def _offers(session: AsyncSession, email: str) -> list[OpsOffer]:
    by = select(User.id, User.email).subquery()
    rows = await session.execute(
        select(TrialOffer, by.c.email)
        .outerjoin(by, by.c.id == TrialOffer.created_by)
        .where(TrialOffer.email == email)
        .order_by(TrialOffer.created_at.desc())
        .limit(10)
    )
    return [
        OpsOffer(
            id=o.id,
            days=o.days,
            reason=o.reason,
            by=actor,
            created_at=o.created_at,
            expires_at=o.expires_at,
            used_at=o.used_at,
            cancelled_at=o.cancelled_at,
        )
        for o, actor in rows
    ]


async def _emails(session: AsyncSession, email: str) -> list[OpsEmail]:
    rows = await session.execute(
        select(OutboundEmail)
        .where(OutboundEmail.to_email == email)
        .order_by(OutboundEmail.created_at.desc())
        .limit(10)
    )
    return [
        OpsEmail(
            at=e.created_at, template=e.template, subject=e.subject, status=e.status, error=e.error
        )
        for e in rows.scalars()
    ]


async def lookup(session: AsyncSession, email: str) -> OpsPerson:
    """Who this email is, what plan applies to them, what they used and what we sent."""
    email = _clean(email)
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    offers, emails = await _offers(session, email), await _emails(session, email)
    if user is None:
        return OpsPerson(
            email=email,
            account=None,
            target="offer",
            target_id=None,
            note=None,
            client=None,
            usage=[],
            cost=[],
            jobs=0,
            emails=emails,
            offers=offers,
            history=[],
        )
    org = await session.get(Organization, user.organization_id) if user.organization_id else None
    target: Any = "none"
    target_id: UUID | None = None
    note: str | None = None
    client: ClientRow | None = None
    if org is not None:
        client = await admin_service.client_row(session, "institute", org.id)
        if user.role in STAFF_ROLES:
            target, target_id = "institute", org.id
        else:
            note = f"Gets access from {org.name}: change the institute's trial instead"
    elif user.role == "candidate":
        target, target_id = "student", user.id
        client = await admin_service.client_row(session, "student", user.id)
    elif user.role == "admin":
        note = "A platform admin account"
    else:
        note = "A team account outside any institute"
    history = (
        await admin_service.history(
            session,
            organization_id=target_id if target == "institute" else None,
            user_id=user.id if target == "student" else None,
            limit=10,
        )
        if target in ("student", "institute")
        else []
    )
    jobs = (
        await session.execute(select(func.count()).select_from(Job).where(Job.owner_id == user.id))
    ).scalar_one()
    person = OpsPerson(
        email=email,
        account=await _account(session, user, org),
        target=target,
        target_id=target_id,
        note=note,
        client=client,
        usage=await _person_usage(session, user.id),
        cost=await admin_service.cost_months(session, [user.id], months=1),
        jobs=int(jobs),
        emails=emails,
        offers=offers,
        history=history,
    )
    await session.commit()  # due changes found on the way (an ended trial) are kept
    return person


# ---------------------------------------------------------------------- trials


def _offer_state(offer: TrialOffer) -> dict[str, Any]:
    return {
        "email": offer.email,
        "days": offer.days,
        "expires_at": offer.expires_at.isoformat(),
        "cancelled": offer.cancelled_at is not None,
    }


async def trial(session: AsyncSession, actor: User, body: OpsTrialInput) -> OpsPerson:
    """Start, extend or stop a trial for any email (see the module notes)."""
    email = _clean(body.email)
    person = await lookup(session, email)
    if person.target in ("student", "institute"):
        assert person.target_id is not None  # noqa: S101 - set with the target
        await admin_service.act(
            session,
            actor,
            person.target,
            person.target_id,
            ActionInput(action=ACTION[body.action], reason=body.reason, days=body.days),
        )
        log.info(
            "ops_trial", email_domain=email.split("@")[1], action=body.action, target=person.target
        )
        return await lookup(session, email)
    if person.target == "none":
        raise ValidationFailedError(person.note or "No trial applies to this account")
    await _offer_action(session, actor, email, body)
    return await lookup(session, email)


async def _offer_action(
    session: AsyncSession, actor: User, email: str, body: OpsTrialInput
) -> None:
    now = datetime.now(UTC)
    offer = await verify_service.open_offer(session, email)
    before = _offer_state(offer) if offer else None
    if body.action == "start":
        if offer is not None:
            raise ValidationFailedError("This email already has an offer: extend or stop it")
        plan = await billing.plan_by_code(session, catalog.STUDENT_TRIAL)
        offer = TrialOffer(
            email=email,
            days=body.days or plan.trial_days or 7,
            reason=body.reason,
            created_by=actor.id,
            expires_at=now + timedelta(days=OFFER_VALID_DAYS),
        )
        session.add(offer)
        try:
            await session.flush()
        except IntegrityError:  # another start for this email won the race
            await session.rollback()
            raise ValidationFailedError(
                "This email already has an offer: extend or stop it"
            ) from None
    elif offer is None:
        raise ValidationFailedError("No account and no open offer for this email")
    elif body.action == "extend":
        if not body.days:
            raise ValidationFailedError("Give days")
        offer.days = min(MAX_TRIAL_DAYS, offer.days + body.days)
    else:  # end
        offer.cancelled_at = now
    await session.flush()
    await audit(
        session,
        actor,
        f"trial_offer.{body.action}",
        before=before,
        after=_offer_state(offer),
        reason=body.reason,
    )
    await session.commit()
    log.info("trial_offer_changed", action=body.action, offer_id=str(offer.id), days=offer.days)


# ---------------------------------------------------------------------- daily


async def daily(session: AsyncSession, settings: Settings, days: int = 14) -> OpsDaily:
    """One row per day (newest first) and the follow-up lists. Each count is one grouped
    query on its own table."""
    tz = settings.ops_timezone
    now = datetime.now(UTC)
    today = (await session.execute(select(func.date(func.timezone(tz, func.now()))))).scalar_one()
    first = today - timedelta(days=days - 1)
    since = now - timedelta(days=days + 1)  # a margin; rows are cut to the window by day
    cells: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    def local_day(column: Any) -> Any:
        return func.date(func.timezone(tz, column))

    async def count(name: str, column: Any, stmt: Select[Any], value: Any = None) -> None:
        d = local_day(column)
        q = (
            stmt.add_columns(d, value if value is not None else func.count())
            .where(column >= since)
            .group_by(d)
        )
        for row in await session.execute(q):
            cells[row[-2]][name] += float(row[-1] or 0)

    own = User.role == "candidate"
    await count(
        "signups",
        User.created_at,
        select().select_from(User).where(own, User.organization_id.is_(None)),
    )
    await count(
        "institute_students",
        User.created_at,
        select().select_from(User).where(own, User.organization_id.is_not(None)),
    )
    await count("verified", User.email_verified_at, select().select_from(User).where(own))
    await count("institutes", Organization.created_at, select().select_from(Organization))
    trial_sub = select().select_from(Subscription).join(Plan, Plan.id == Subscription.plan_id)
    await count("trials_started", Subscription.started_at, trial_sub.where(Plan.is_trial.is_(True)))
    await count("trials_ended", Subscription.ended_at, trial_sub.where(Plan.is_trial.is_(True)))
    # New paying: a paid plan started by a holder who had no paid plan before (an upgrade
    # from Standard to Intensive isn't a new paying client).
    earlier = aliased(Subscription)
    earlier_plan = aliased(Plan)
    paid_before = (
        select(earlier.id)
        .join(earlier_plan, earlier_plan.id == earlier.plan_id)
        .where(
            earlier.started_at < Subscription.started_at,
            earlier_plan.is_trial.is_(False),
            earlier_plan.code != catalog.STUDENT_DEFAULT,
            or_(
                and_(Subscription.user_id.is_not(None), earlier.user_id == Subscription.user_id),
                and_(
                    Subscription.organization_id.is_not(None),
                    earlier.organization_id == Subscription.organization_id,
                ),
            ),
        )
        .exists()
    )
    await count(
        "paid_started",
        Subscription.started_at,
        trial_sub.where(
            Plan.is_trial.is_(False), Plan.code != catalog.STUDENT_DEFAULT, ~paid_before
        ),
    )
    for meter, name in (
        ("job_added", "jobs_added"),
        ("match_check", "match_checks"),
        ("open_search", "open_search"),
        ("recheck", "rechecks"),
    ):
        await count(
            name,
            UsageEvent.created_at,
            select()
            .select_from(UsageEvent)
            .where(UsageEvent.meter == meter, UsageEvent.state.in_(billing.COUNTED)),
            func.sum(UsageEvent.qty),
        )
    await count("model_calls", LLMCall.created_at, select().select_from(LLMCall))
    await count(
        "model_errors",
        LLMCall.created_at,
        select().select_from(LLMCall).where(LLMCall.status != "success"),
    )
    await count(
        "model_cost_usd",
        LLMCall.created_at,
        select().select_from(LLMCall),
        func.coalesce(func.sum(LLMCall.cost_usd), 0),
    )
    await count(
        "emails_sent",
        OutboundEmail.created_at,
        select().select_from(OutboundEmail).where(OutboundEmail.status != "failed"),
    )
    await count(
        "emails_failed",
        OutboundEmail.created_at,
        select().select_from(OutboundEmail).where(OutboundEmail.status == "failed"),
    )
    # Active: distinct accounts that signed in or used a meter that day.
    acts = (
        select(UserSession.user_id.label("u"), local_day(UserSession.created_at).label("d"))
        .where(UserSession.created_at >= since)
        .union(
            select(UsageEvent.user_id, local_day(UsageEvent.created_at)).where(
                UsageEvent.created_at >= since, UsageEvent.user_id.is_not(None)
            )
        )
        .subquery()
    )
    for d, n in await session.execute(
        select(acts.c.d, func.count(func.distinct(acts.c.u))).group_by(acts.c.d)
    ):
        cells[d]["active"] += n

    rows = []
    for i in range(days):
        d = today - timedelta(days=i)
        c = cells.get(d, {})
        rows.append(
            OpsDay(
                day=d,
                **{
                    k: (round(c.get(k, 0.0), 4) if k == "model_cost_usd" else int(c.get(k, 0)))
                    for k in OpsDay.model_fields
                    if k != "day"
                },
            )
        )
    assert rows[-1].day == first  # noqa: S101 - the window is exactly `days` long

    clients = (await admin_service.list_clients(session, include_free=True, limit=100000)).rows
    ending = sorted(
        (
            r
            for r in clients
            if r.trial_days_left is not None
            and r.trial_ends_at is not None
            and r.trial_ends_at <= now + timedelta(days=ENDING_SOON_DAYS)
        ),
        key=lambda r: r.trial_ends_at or now,
    )
    new = [r for r in clients if r.created_at >= now - timedelta(days=NEW_CLIENT_DAYS)]
    unverified_users = (
        await session.execute(
            select(User)
            .where(
                own,
                User.organization_id.is_(None),
                User.email_verified_at.is_(None),
                User.created_at < now - timedelta(days=1),
                User.created_at >= now - timedelta(days=UNVERIFIED_DAYS),
            )
            .order_by(User.created_at.desc())
            .limit(50)
        )
    ).scalars()
    unverified = [await _account(session, u, None) for u in unverified_users]
    return OpsDaily(
        timezone=tz, days=rows, trials_ending=ending, new_clients=new, unverified=unverified
    )
