"""Shared request dependencies."""

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing import service as billing
from app.core.call_context import CallContext, set_context
from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, UnauthenticatedError
from app.db.models import STAFF_ROLES, User
from app.db.session import get_session
from app.services import auth_service


async def current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    """The signed-in user, or 401 UNAUTHENTICATED."""
    token = request.cookies.get(settings.session_cookie_name)
    user = await auth_service.user_for_token(session, token) if token else None
    if user is None:
        raise UnauthenticatedError("Sign in to continue")
    # Outside calls this request causes are recorded as this user's (ADR-0011).
    route = request.scope.get("route")
    set_context(
        CallContext(
            trigger="request",
            user_id=user.id,
            origin=f"{request.method} {getattr(route, 'path', request.url.path)}",
        )
    )
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    """The signed-in user if an admin (changes that affect every account), else 403."""
    if user.role != "admin":  # also checked after staff_user on staff routers
        raise ForbiddenError("Only an admin can change this")
    return user


async def staff_user(user: User = Depends(current_user)) -> User:
    """The signed-in admin or recruiter. A candidate's account gets 403 on every team page
    and API (it has its own under /me)."""
    if user.role not in STAFF_ROLES:
        raise ForbiddenError("This page is for the hiring team")
    return user


async def candidate_user(user: User = Depends(current_user)) -> User:
    """The signed-in candidate, else 403."""
    if user.role != "candidate":
        raise ForbiddenError("This page is for candidates")
    return user


# Writes that stay allowed on an ended plan: passive tracking, not changes.
_ALWAYS_WRITABLE = ("/prep/events",)


async def active_plan_for_writes(
    request: Request,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Changes need an active plan (docs/adr/0018): when an institute's trial ended or a
    plan is suspended, everything stays readable and changes answer 402 PLAN_INACTIVE.
    Mounted on the team and candidate routers next to the role check."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.url.path.endswith(_ALWAYS_WRITABLE):
        return
    sub = await billing.subscription_for(session, user)
    await session.commit()  # subscription_for may apply a due change (trial end)
    billing.require_active(sub)


async def require_org_admin(user: User = Depends(current_user)) -> User:
    """An institute's admin (or the platform admin inside an institute), else 403."""
    if user.role not in ("org_admin", "admin") or user.organization_id is None:
        raise ForbiddenError("Only your institute's admin can change this")
    return user


async def require_platform_admin(user: User = Depends(current_user)) -> User:
    """The platform admin (the /admin console), else 403."""
    if user.role != "admin":
        raise ForbiddenError("This page is for the platform admin")
    return user
