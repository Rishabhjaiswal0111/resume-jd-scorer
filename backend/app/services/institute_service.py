"""Institutes (docs/adr/0018): making one, its people, and what its admin can change.

Every change here goes through `audit` (admin_actions), so an institute's History tab and
the platform's audit trail show who changed what, when and why.
"""

import secrets
import string
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import catalog
from app.billing import service as billing
from app.core.errors import AppError, LimitReachedError, NotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.core.security import hash_password
from app.db.models import AdminAction, Organization, Subscription, User
from app.services.auth_service import get_user_by_email

log = get_logger(__name__)

_CODE_ALPHABET = string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"


class EmailTakenError(AppError):
    code = "EMAIL_TAKEN"
    http_status = 409


def new_invite_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


async def audit(
    session: AsyncSession,
    actor: User | None,
    action: str,
    *,
    organization_id: UUID | None = None,
    subject_user_id: UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    """Record one change (the caller commits with the change itself)."""
    session.add(
        AdminAction(
            actor_id=actor.id if actor else None,
            action=action,
            organization_id=organization_id,
            subject_user_id=subject_user_id,
            before=before,
            after=after,
            reason=reason,
        )
    )
    log.info(
        "admin_action",
        action=action,
        actor_id=str(actor.id) if actor else None,
        organization_id=str(organization_id) if organization_id else None,
        subject_user_id=str(subject_user_id) if subject_user_id else None,
    )


def subscription_snapshot(sub: Subscription | None) -> dict[str, Any] | None:
    if sub is None:
        return None
    return {
        "plan": f"{sub.plan.code}.v{sub.plan.version}",
        "status": sub.status,
        "trial_ends_at": sub.trial_ends_at.isoformat() if sub.trial_ends_at else None,
        "seats": sub.seats_contracted,
        "per_student_cap": sub.per_student_cap,
        "overrides": sub.overrides or {},
    }


async def create_institute(
    session: AsyncSession,
    actor: User | None,
    *,
    name: str,
    plan_code: str = catalog.INSTITUTE_TRIAL,
    seats: int | None = None,
    reason: str | None = None,
) -> Organization:
    """A new institute on a plan (a 30-day trial unless told otherwise). Commits."""
    name = " ".join(name.split())
    if not name:
        raise ValidationFailedError("Enter the institute's name")
    taken = (
        await session.execute(
            select(Organization.id).where(func.lower(Organization.name) == name.lower())
        )
    ).first()
    if taken is not None:
        raise ValidationFailedError(f"An institute called “{name}” already exists")
    org = Organization(
        name=name, invite_code=new_invite_code(), created_by=actor.id if actor else None
    )
    session.add(org)
    await session.flush()
    plan = await billing.plan_by_code(session, plan_code)
    if plan.audience != "institute":
        raise ValidationFailedError("Pick an institute plan")
    sub = await billing.start_subscription(
        session, plan, organization_id=org.id, seats=seats, reason=reason
    )
    await audit(
        session,
        actor,
        "institute.create",
        organization_id=org.id,
        after={"name": name, **(subscription_snapshot(sub) or {})},
        reason=reason,
    )
    await session.commit()
    log.info("institute_created", organization_id=str(org.id), plan=plan_code)
    return org


async def add_staff(
    session: AsyncSession,
    actor: User | None,
    organization_id: UUID,
    *,
    email: str,
    name: str,
    password: str,
    role: str = "recruiter",
) -> User:
    """A team account in this institute, within its staff seats. Commits."""
    if role not in ("org_admin", "recruiter"):
        raise ValidationFailedError("A team account is an institute admin or a recruiter")
    email = email.strip().lower()
    if "@" not in email:
        raise ValidationFailedError("Enter a valid email address")
    if await get_user_by_email(session, email) is not None:
        raise EmailTakenError("An account with this email already exists")
    sub = await billing.org_subscription(session, organization_id)
    billing.require_active(sub)
    cap = billing.staff_limit(billing.entitlements(sub), sub.seats_contracted)
    taken = await billing.staff_used(session, organization_id)
    if cap is not None and taken >= cap:
        raise LimitReachedError(
            f"Your plan has room for {cap} team accounts",
            details={"meter": "staff", "used": taken, "limit": cap, "scope": "plan"},
        )
    user = User(
        email=email,
        name=" ".join(name.split()) or email.split("@")[0],
        password_hash=hash_password(password),
        role=role,
        organization_id=organization_id,
        is_demo=False,
        # Made by us or the institute, not signed up: nothing to confirm (as upsert_user).
        email_verified_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    await audit(
        session,
        actor,
        "institute.add_staff",
        organization_id=organization_id,
        subject_user_id=user.id,
        after={"email": email, "role": role},
    )
    await session.commit()
    return user


async def get(session: AsyncSession, organization_id: UUID) -> Organization:
    org = await session.get(Organization, organization_id)
    if org is None:
        raise NotFoundError("Institute not found")
    return org


async def new_code(session: AsyncSession, actor: User, organization_id: UUID) -> Organization:
    """A new invite code (the old one stops working; joined students stay)."""
    org = await get(session, organization_id)
    old = org.invite_code
    org.invite_code = new_invite_code()
    await audit(
        session,
        actor,
        "institute.new_code",
        organization_id=org.id,
        before={"invite_code": old},
        after={"invite_code": org.invite_code},
    )
    await session.commit()
    return org


async def set_student_cap(
    session: AsyncSession, actor: User, organization_id: UUID, cap: int | None
) -> Subscription:
    if cap is not None and cap < 1:
        raise ValidationFailedError("A cap is at least 1 check a month")
    sub = await billing.org_subscription(session, organization_id)
    before = sub.per_student_cap
    sub.per_student_cap = cap
    await audit(
        session,
        actor,
        "institute.student_cap",
        organization_id=organization_id,
        before={"per_student_cap": before},
        after={"per_student_cap": cap},
    )
    await session.commit()
    return sub
