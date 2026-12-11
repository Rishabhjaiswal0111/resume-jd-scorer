"""`make billing who=<email | institute name | invite code>`: everything that decides one
client's limits, for debugging "why was I stopped?" (docs/adr/0018).

Prints the subscription history, the plan version's entitlements, overrides, grants,
each meter (used / limit), the latest usage events with their state and refs, and the
client's History (admin_actions). `make emails [to=]` lists the outgoing mail.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import service as billing
from app.db.models import (
    METERS,
    AdminAction,
    Grant,
    Organization,
    OutboundEmail,
    Subscription,
    UsageEvent,
    User,
)


async def report(session: AsyncSession, who: str) -> str:
    key = who.strip()
    org = (
        await session.execute(
            select(Organization).where(
                or_(
                    func.lower(Organization.name) == key.lower(),
                    Organization.invite_code == key.upper(),
                )
            )
        )
    ).scalar_one_or_none()
    user = None
    if org is None:
        user = (
            (await session.execute(select(User).where(User.email == key.lower())))
            .unique()
            .scalar_one_or_none()
        )
        if user is None:
            return f"No institute or account matches {who!r}"
        if user.organization_id is not None:
            org = await session.get(Organization, user.organization_id)
    lines: list[str] = []
    if user is not None:
        lines.append(
            f"Account {user.email}  role={user.role}  verified={user.email_verified_at is not None}"
            f"  institute={org.name if org else '-'}  college={user.college or '-'}"
        )
    sub = (
        await billing.org_subscription(session, org.id)
        if org is not None
        else await billing.subscription_for(session, user)  # type: ignore[arg-type]
    )
    await session.commit()
    if sub is None:
        return "\n".join([*lines, "No subscription: a platform account (no limits)."])
    holder = Subscription.organization_id == org.id if org else Subscription.user_id == sub.user_id
    lines.append(f"\nInstitute {org.name}  code={org.invite_code}" if org else "")
    lines.append("Subscriptions (newest first):")
    for s in (
        await session.execute(
            select(Subscription).where(holder).order_by(Subscription.started_at.desc())
        )
    ).scalars():
        lines.append(
            f"  {'*' if s.is_current else ' '} {s.plan.code}.v{s.plan.version:<3} {s.status:9s}"
            f" started {s.started_at:%Y-%m-%d %H:%M}"
            f"  period {s.period_start:%Y-%m-%d} → {s.period_end:%Y-%m-%d}"
            f"{'  trial ends ' + format(s.trial_ends_at, '%Y-%m-%d') if s.trial_ends_at else ''}"
            f"{'  seats ' + str(s.seats_contracted) if s.seats_contracted else ''}"
            f"{'  reason: ' + s.status_reason if s.status_reason else ''}"
        )
    ents = billing.entitlements(sub)
    lines.append(f"\nFeatures: {', '.join(k for k, v in ents.features.items() if v) or '-'}")
    lines.append(f"Limits:   {ents.limits}")
    if sub.overrides:
        lines.append(f"Overrides: {sub.overrides}")
    if sub.per_student_cap:
        lines.append(f"Per-student cap: {sub.per_student_cap}")
    lines.append("\nMeters this period:")
    for meter in METERS:
        m = await billing.meter_status(session, sub, meter)
        if m.used or m.limit is not None:
            lines.append(f"  {meter:12s} {m.used:5d} / {m.limit if m.limit is not None else '∞'}")
    grants = list(
        (await session.execute(select(Grant).where(Grant.subscription_id == sub.id))).scalars()
    )
    if grants:
        lines.append("\nGrants:")
        for g in grants:
            lines.append(f"  +{g.qty} {g.meter} until {g.expires_at:%Y-%m-%d}: {g.reason}")
    lines.append("\nLatest usage events:")
    for e in (
        await session.execute(
            select(UsageEvent)
            .where(UsageEvent.subscription_id == sub.id)
            .order_by(UsageEvent.created_at.desc())
            .limit(25)
        )
    ).scalars():
        lines.append(
            f"  {e.created_at:%m-%d %H:%M} {e.meter:12s} {e.state:9s} {e.ref}"
            f"{'  (' + e.note + ')' if e.note else ''}"
        )
    actions = (
        await session.execute(
            select(AdminAction)
            .where(
                AdminAction.organization_id == org.id
                if org
                else AdminAction.subject_user_id == sub.user_id
            )
            .order_by(AdminAction.created_at.desc())
            .limit(15)
        )
    ).scalars()
    rows = [f"  {a.created_at:%Y-%m-%d %H:%M} {a.action}: {a.reason or ''}" for a in actions]
    if rows:
        lines += ["\nHistory:", *rows]
    return "\n".join(line for line in lines if line is not None)


async def emails(session: AsyncSession, to: str | None, limit: int = 30) -> str:
    stmt = select(OutboundEmail).order_by(OutboundEmail.created_at.desc()).limit(limit)
    if to:
        stmt = stmt.where(OutboundEmail.to_email == to.strip().lower())
    rows = [
        f"{e.created_at:%Y-%m-%d %H:%M}  {e.status:7s} {e.backend:7s} {e.template:14s}"
        f" {e.to_email}{'  ERROR ' + e.error if e.error else ''}"
        for e in (await session.execute(stmt)).scalars()
    ]
    return "\n".join(rows) or "No emails"
