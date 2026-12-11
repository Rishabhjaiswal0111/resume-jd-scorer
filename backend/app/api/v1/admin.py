"""The platform admin console API (docs/adr/0018 §10). Platform admin only: every route
here depends on `require_platform_admin` (mounted in app/api/v1/__init__.py)."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_platform_admin
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.session import get_session
from app.schemas.admin import (
    ActionInput,
    AdminAnalytics,
    ClientDetail,
    ClientList,
    ControlInput,
    ControlRow,
    HistoryRow,
    MovePlan,
    NewInstitute,
    NewPlanVersion,
    OpsDaily,
    OpsLookup,
    OpsPerson,
    OpsTrialInput,
    PlanRow,
)
from app.services import admin_service, ops_service

router = APIRouter(prefix="/admin", tags=["admin"])
Kind = Literal["institute", "student"]


@router.get("/clients", response_model=ClientList)
async def clients(
    kind: Kind | None = None,
    plan: str | None = None,
    status: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    trial_ending_days: int | None = Query(default=None, ge=0, le=90),
    at_limit: bool = False,
    include_free: bool = False,
    session: AsyncSession = Depends(get_session),
) -> ClientList:
    """Institutes and students on their own plans (Free students only when asked)."""
    return await admin_service.list_clients(
        session,
        kind=kind,
        plan=plan,
        status=status,
        query=q,
        trial_ending_days=trial_ending_days,
        at_limit=at_limit,
        include_free=include_free,
    )


@router.post("/institutes", response_model=ClientDetail, status_code=201)
async def new_institute(
    body: NewInstitute,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> ClientDetail:
    """A new institute (a 30-day trial unless another plan is given), optionally with its
    first admin account."""
    org = await admin_service.new_institute(session, actor, body)
    return await admin_service.client_detail(session, "institute", org.id)


@router.get("/clients/{kind}/{client_id}", response_model=ClientDetail)
async def client(
    kind: Kind, client_id: UUID, session: AsyncSession = Depends(get_session)
) -> ClientDetail:
    return await admin_service.client_detail(session, kind, client_id)


@router.post("/clients/{kind}/{client_id}/actions", response_model=ClientDetail)
async def act(
    kind: Kind,
    client_id: UUID,
    body: ActionInput,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> ClientDetail:
    """Change plan, extend a trial, suspend / resume, grant, override a limit, reset usage,
    set seats, add a team account, new invite code. Every action needs a reason and is
    written to the client's History."""
    return await admin_service.act(session, actor, kind, client_id, body)


@router.get("/plans", response_model=list[PlanRow])
async def plans(session: AsyncSession = Depends(get_session)) -> list[PlanRow]:
    return await admin_service.list_plans(session)


@router.post("/plans", response_model=PlanRow, status_code=201)
async def new_plan_version(
    body: NewPlanVersion,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> PlanRow:
    """A new version of a plan. New clients get it; existing ones stay until moved."""
    return await admin_service.new_plan_version(session, actor, body)


@router.post("/plans/{plan_id}/retire", status_code=204)
async def retire(
    plan_id: UUID,
    body: ControlInput,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> None:
    await admin_service.retire_plan(session, actor, plan_id, body.reason)


@router.post("/plans/{plan_id}/move", response_model=dict[str, int])
async def move(
    plan_id: UUID,
    body: MovePlan,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    moved = await admin_service.move_clients(session, actor, plan_id, body.to_version, body.reason)
    return {"moved": moved}


@router.get("/controls", response_model=list[ControlRow])
async def controls(session: AsyncSession = Depends(get_session)) -> list[ControlRow]:
    return await admin_service.list_controls(session)


@router.put("/controls/{key}", response_model=list[ControlRow])
async def set_control(
    key: str,
    body: ControlInput,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> list[ControlRow]:
    return await admin_service.set_control(session, actor, key, body.on, body.reason)


@router.get("/history", response_model=list[HistoryRow])
async def history(session: AsyncSession = Depends(get_session)) -> list[HistoryRow]:
    """Every console change, newest first (the audit trail)."""
    return await admin_service.history(session, limit=300)


@router.get("/analytics", response_model=AdminAnalytics)
async def analytics(
    session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)
) -> AdminAnalytics:
    return await admin_service.analytics(session, settings)


# ---------------------------------------------------------------------- ops (ADR-0020)


@router.post("/ops/person", response_model=OpsPerson)
async def ops_person(body: OpsLookup, session: AsyncSession = Depends(get_session)) -> OpsPerson:
    """Anyone by email: account, institute, plan, usage, emails sent, trial offers. A POST
    so the email stays out of URLs and access logs. Changes nothing (beyond applying a
    trial end that was already due)."""
    return await ops_service.lookup(session, body.email)


@router.post("/ops/trial", response_model=OpsPerson)
async def ops_trial(
    body: OpsTrialInput,
    actor: User = Depends(require_platform_admin),
    session: AsyncSession = Depends(get_session),
) -> OpsPerson:
    """Start, extend or stop a trial for any email. No account yet: a trial offer that
    starts when the email signs up and confirms it."""
    return await ops_service.trial(session, actor, body)


@router.get("/ops/daily", response_model=OpsDaily)
async def ops_daily(
    days: int = Query(default=14, ge=1, le=90),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> OpsDaily:
    """Day-by-day numbers (in the ops time zone) and the follow-up lists."""
    return await ops_service.daily(session, settings, days)
