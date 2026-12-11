"""Confirming a student's email with a 6-digit code (docs/adr/0018).

Why: a free trial and every counted action need a real inbox, so one person can't take a
new trial with each made-up address. On confirmation a student on their own starts the
7-day trial (once per account, unless trials are paused), or the trial an ops offer
promised this email (docs/adr/0020), and an invite from a classmate
is credited to both.

Limits: a new code at most once a minute and 5 an hour; 5 wrong tries spend a code;
codes last `email_code_minutes`. Only a code's SHA-256 is stored.
"""

import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import catalog, controls
from app.billing import service as billing
from app.core.config import Settings
from app.core.errors import AppError, ValidationFailedError
from app.core.logging import get_logger
from app.core.security import token_hash
from app.db.models import EmailCode, Grant, Plan, Subscription, TrialOffer, User
from app.services import email_service

log = get_logger(__name__)

MAX_ATTEMPTS = 5
REFERRAL_JOBS = 2
REFERRAL_MONTHLY_CAP = 10


class CodeTooSoonError(AppError):
    code = "CODE_TOO_SOON"
    http_status = 429


@dataclass
class SentCode:
    sent_to: str
    expires_at: datetime
    dev_code: str | None  # only with the console backend outside prod


async def send_code(session: AsyncSession, settings: Settings, user: User) -> SentCode:
    now = datetime.now(UTC)
    recent = list(
        (
            await session.execute(
                select(EmailCode.created_at).where(
                    EmailCode.user_id == user.id, EmailCode.created_at > now - timedelta(hours=1)
                )
            )
        ).scalars()
    )
    if recent and max(recent) > now - timedelta(minutes=1):
        raise CodeTooSoonError("We just sent a code. Wait a minute before asking again.")
    if len(recent) >= 5:
        raise CodeTooSoonError("Too many codes asked for. Try again in an hour.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires = now + timedelta(minutes=settings.email_code_minutes)
    session.add(
        EmailCode(user_id=user.id, purpose="verify", code_hash=token_hash(code), expires_at=expires)
    )
    await email_service.send(
        session,
        settings,
        to=user.email,
        template="verify_code",
        subject="Your JD Scorer code",
        body=(
            f"Hi {user.name.split()[0]},\n\nYour code is {code}. It works for "
            f"{settings.email_code_minutes} minutes.\n\nIf you didn't sign up, ignore this email."
        ),
        user_id=user.id,
        secret=code,
    )
    await session.commit()
    console = settings.email_backend == "console" and not settings.is_prod
    if console:
        log.info("email_code_dev", user_id=str(user.id), code=code)
    return SentCode(sent_to=user.email, expires_at=expires, dev_code=code if console else None)


async def confirm(session: AsyncSession, settings: Settings, user: User, code: str) -> User:
    account = await session.get(User, user.id)
    assert account is not None  # noqa: S101 - the signed-in user
    if account.email_verified_at is not None:
        return account
    now = datetime.now(UTC)
    row = (
        await session.execute(
            select(EmailCode)
            .where(
                EmailCode.user_id == user.id,
                EmailCode.used_at.is_(None),
                EmailCode.expires_at > now,
            )
            .order_by(EmailCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise ValidationFailedError("That code has expired. Ask for a new one.")
    row.attempts += 1
    if not hmac.compare_digest(row.code_hash, token_hash(code.strip())):
        if row.attempts >= MAX_ATTEMPTS:
            row.used_at = now
        await session.commit()
        log.info("email_code_wrong", user_id=str(user.id), attempts=row.attempts)
        raise ValidationFailedError("That code isn't right")
    row.used_at = now
    account.email_verified_at = now
    await session.flush()
    await on_verified(session, settings, account)
    await session.commit()
    log.info("email_verified", user_id=str(user.id))
    return account


async def on_verified(session: AsyncSession, settings: Settings, user: User) -> None:
    """Start the student's trial (once) and credit an invite. The caller commits."""
    if user.role != "candidate" or user.organization_id is not None:
        return
    had_trial = (
        await session.execute(
            select(Subscription.id)
            .join(Plan, Plan.id == Subscription.plan_id)
            .where(Subscription.user_id == user.id, Plan.is_trial.is_(True))
            .limit(1)
        )
    ).first()
    offer = await _open_offer(session, user.email) if had_trial is None else None
    if offer is not None:
        # Ops promised this email a trial: it starts even while trials are paused.
        plan = await billing.plan_by_code(session, catalog.STUDENT_TRIAL)
        sub = await billing.start_subscription(
            session, plan, user_id=user.id, reason=f"Trial offer: {offer.reason}"[:500]
        )
        sub.trial_ends_at = sub.period_end = sub.started_at + timedelta(days=offer.days)
        offer.used_at, offer.used_by = datetime.now(UTC), user.id
        log.info("trial_offer_used", user_id=str(user.id), offer_id=str(offer.id), days=offer.days)
    elif had_trial is None and not await controls.is_on(session, "pause_trials"):
        plan = await billing.plan_by_code(session, catalog.STUDENT_TRIAL)
        await billing.start_subscription(
            session, plan, user_id=user.id, reason="Started when the email was confirmed"
        )
    await _credit_referral(session, user)


async def _open_offer(session: AsyncSession, email: str) -> TrialOffer | None:
    """The open, unexpired trial offer for this email (locked: it is used once)."""
    return (
        await session.execute(
            select(TrialOffer)
            .where(
                TrialOffer.email == email.lower(),
                TrialOffer.used_at.is_(None),
                TrialOffer.cancelled_at.is_(None),
                TrialOffer.expires_at > datetime.now(UTC),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()


async def _credit_referral(session: AsyncSession, user: User) -> None:
    if user.referred_by is None or user.referral_credited_at is not None:
        return
    referrer = await session.get(User, user.referred_by)
    now = datetime.now(UTC)
    for account in (user, referrer):
        if account is None or account.organization_id is not None:
            continue
        sub = await billing.subscription_for(session, account)
        if sub is None:
            continue
        if account is referrer:
            given = (
                await session.execute(
                    select(func.coalesce(func.sum(Grant.qty), 0)).where(
                        Grant.subscription_id == sub.id,
                        Grant.reason.like("Invited a classmate%"),
                        Grant.created_at >= sub.period_start,
                    )
                )
            ).scalar_one()
            if given + REFERRAL_JOBS > REFERRAL_MONTHLY_CAP:
                log.info("referral_cap_reached", user_id=str(account.id))
                continue
        session.add(
            Grant(
                subscription_id=sub.id,
                meter="job_added",
                qty=REFERRAL_JOBS,
                expires_at=sub.period_end,
                reason=f"Invited a classmate ({'joined' if account is user else 'invited'})",
            )
        )
    user.referral_credited_at = now
    log.info("referral_credited", user_id=str(user.id), referrer_id=str(user.referred_by))
