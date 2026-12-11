"""Plan upkeep, run by the worker every few minutes (docs/adr/0018):

- trials that ended move on (a student to Free, an institute to "ended": read-only);
- finished months start the next period;
- the 80% warning is emailed once per period (a student on their own; an institute's
  admins).

The same changes also happen on demand when anyone's plan is read (service.apply_due),
so nothing waits on this loop; it makes sure they happen even when nobody signs in.
Each run returns what it did, and logs `billing_upkeep` with the counts.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.billing import service as billing
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import Organization, Subscription, User
from app.services import email_service

log = get_logger(__name__)

WARN_SHARE = 0.8
MAIN = {True: "match_check", False: "job_added"}  # institute? -> its main meter


@dataclass
class UpkeepResult:
    trials_ended: int = 0
    periods_rolled: int = 0
    warnings_sent: int = 0


async def run(
    sessionmaker: async_sessionmaker[AsyncSession], settings: Settings, now: datetime | None = None
) -> UpkeepResult:
    now = now or datetime.now(UTC)
    result = UpkeepResult()
    async with sessionmaker() as session:
        due = list(
            (
                await session.execute(
                    select(Subscription).where(
                        Subscription.is_current.is_(True),
                        or_(
                            (Subscription.status == "trial") & (Subscription.trial_ends_at <= now),
                            (Subscription.status == "active") & (Subscription.period_end <= now),
                        ),
                    )
                )
            ).scalars()
        )
        for sub in due:
            # One at a time: a conflict on one (a request changed it meanwhile) mustn't
            # undo the others.
            was_trial = sub.status == "trial"
            try:
                await billing.apply_due(session, sub, now)
                await session.commit()
            except Exception:
                await session.rollback()
                log.exception("billing_upkeep_item_failed", subscription_id=str(sub.id))
                continue
            result.trials_ended += was_trial
            result.periods_rolled += not was_trial
    async with sessionmaker() as session:
        result.warnings_sent = await _warnings(session, settings)
    if result.trials_ended or result.periods_rolled or result.warnings_sent:
        log.info("billing_upkeep", **result.__dict__)
    return result


async def _warnings(session: AsyncSession, settings: Settings) -> int:
    subs = list(
        (
            await session.execute(
                select(Subscription).where(
                    Subscription.is_current.is_(True),
                    Subscription.status.in_(billing.ACTIVE),
                    or_(
                        Subscription.warned_period_start.is_(None),
                        Subscription.warned_period_start != Subscription.period_start,
                    ),
                )
            )
        ).scalars()
    )
    sent = 0
    for sub in subs:
        meter = MAIN[sub.organization_id is not None]
        status = await billing.meter_status(session, sub, meter)
        if status.limit is None or status.limit == 0 or status.used < WARN_SHARE * status.limit:
            continue
        for to, name in await _recipients(session, sub):
            await email_service.send(
                session,
                settings,
                to=to,
                template="usage_warning",
                subject="You've used most of this month's allowance",
                body=(
                    f"Hi {name},\n\n{status.used} of {status.limit} "
                    f"{'checks' if sub.organization_id else 'jobs'} are used this month. "
                    f"It resets on {status.resets_at:%d %b}.\n"
                ),
            )
        sub.warned_period_start = sub.period_start
        sent += 1
    await session.commit()
    return sent


async def _recipients(session: AsyncSession, sub: Subscription) -> list[tuple[str, str]]:
    if sub.user_id is not None:
        user = await session.get(User, sub.user_id)
        return [(user.email, user.name.split()[0])] if user else []
    org = await session.get(Organization, sub.organization_id)
    admins = (
        await session.execute(
            select(User.email, User.name).where(
                User.organization_id == sub.organization_id, User.role == "org_admin"
            )
        )
    ).all()
    return [(email, name.split()[0]) for email, name in admins] if org else []
