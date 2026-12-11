"""The platform admin console (docs/adr/0018 §10). Money is in paise (₹1 = 100)."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.plans import MeterView

ClientKind = Literal["institute", "student"]


class ClientRow(BaseModel):
    kind: ClientKind
    id: UUID  # the institute, or the student's account
    name: str
    email: str | None  # students
    college: str | None  # students: as typed at sign-up
    plan: str  # shown name
    plan_code: str
    plan_version: int
    status: str
    trial_ends_at: datetime | None
    trial_days_left: int | None
    seats_used: int | None
    seats: int | None
    main_meter: MeterView | None  # match checks (institutes) or jobs added (students)
    at_limit: list[str]  # meters used up this period
    last_active: datetime | None
    created_at: datetime


class ClientList(BaseModel):
    rows: list[ClientRow]
    total: int


class UsageDay(BaseModel):
    day: date
    meter: str
    count: int


class CostMonth(BaseModel):
    month: str  # 2026-12
    model_calls: int
    model_cost_usd: float
    youtube_units: int
    open_search_credits: int


class HistoryRow(BaseModel):
    at: datetime
    actor: str | None
    action: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    reason: str | None


class Person(BaseModel):
    id: UUID
    name: str
    email: str
    role: str
    last_active: datetime | None


class ClientDetail(BaseModel):
    row: ClientRow
    invite_code: str | None
    period_start: datetime | None
    period_end: datetime | None
    meters: list[MeterView]
    features: dict[str, bool]
    limits: dict[str, int]
    overrides: dict[str, Any]
    per_student_cap: int | None
    staff: list[Person]
    students: int
    programs: int
    grants: list[dict[str, Any]]
    usage: list[UsageDay]  # last 30 days
    cost: list[CostMonth]
    history: list[HistoryRow]
    revenue_month_paise: int  # booked this month (price x seats), not payments


class NewInstitute(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    plan_code: str = "institute_trial"
    seats: int | None = Field(default=None, ge=1, le=100000)
    admin_email: str | None = None  # the institute's first admin account
    admin_name: str | None = None
    admin_password: str | None = Field(default=None, min_length=8)
    reason: str | None = None


class ActionInput(BaseModel):
    """One console action on a client. `reason` is required for every change."""

    action: Literal[
        "change_plan",
        "start_trial",
        "extend_trial",
        "end_trial",
        "suspend",
        "resume",
        "grant",
        "override",
        "clear_override",
        "reset_usage",
        "set_seats",
        "set_student_cap",
        "add_staff",
        "new_code",
    ]
    reason: str = Field(min_length=3, max_length=500)
    plan_code: str | None = None
    plan_version: int | None = None
    days: int | None = Field(default=None, ge=1, le=90)
    meter: str | None = None
    qty: int | None = Field(default=None, ge=1, le=100000)
    name: str | None = None  # the limit or feature to override
    value: int | bool | None = None
    until: datetime | None = None
    seats: int | None = Field(default=None, ge=1, le=100000)
    cap: int | None = Field(default=None, ge=1, le=100000)  # set_student_cap; none clears it
    email: str | None = None
    staff_name: str | None = None
    password: str | None = Field(default=None, min_length=8)
    role: str | None = None


class PlanRow(BaseModel):
    id: UUID
    code: str
    version: int
    audience: str
    name: str
    is_trial: bool
    trial_days: int | None
    prices: dict[str, int]
    entitlements: dict[str, Any]
    retired: bool
    clients: int
    created_at: datetime


class NewPlanVersion(BaseModel):
    """A copy of the newest version of `code` with these changes. Existing clients stay
    on their version until moved."""

    code: str
    reason: str = Field(min_length=3, max_length=500)
    name: str | None = None
    prices: dict[str, int] | None = None
    features: dict[str, bool] | None = None
    limits: dict[str, int | None] | None = None  # None removes a limit
    trial_days: int | None = None


class MovePlan(BaseModel):
    to_version: int
    reason: str = Field(min_length=3, max_length=500)


class ControlRow(BaseModel):
    key: str
    on: bool
    reason: str | None
    updated_at: datetime | None
    updated_by: str | None


class ControlInput(BaseModel):
    on: bool
    reason: str = Field(min_length=3, max_length=500)


class Lead(BaseModel):
    college: str
    students: int
    paying: int


class WeekTrials(BaseModel):
    week: date
    started: int
    converted: int


class PoolUse(BaseModel):
    pool: str  # platform_feed | students
    credits: int
    limit: int | None


class AdminAnalytics(BaseModel):
    revenue_month_paise: int
    paying_students: int
    paying_institutes: int
    trial_students: int
    trial_institutes: int
    active_day: int
    active_week: int
    trials: list[WeekTrials]  # last 8 weeks
    usage: list[UsageDay]  # last 30 days, every meter
    at_limit: list[ClientRow]  # the upsell list
    cost: list[dict[str, Any]]  # per client this month: name, cost_usd, revenue_paise
    open_search: list[PoolUse]
    leads: list[Lead]  # colleges with students on their own plans


# ---------------------------------------------------------------------- ops (ADR-0020)


class OpsAccount(BaseModel):
    id: UUID
    name: str
    email: str
    role: str
    verified: bool
    college: str | None
    institute_id: UUID | None
    institute: str | None
    created_at: datetime
    last_active: datetime | None


class OpsOffer(BaseModel):
    id: UUID
    days: int
    reason: str
    by: str | None
    created_at: datetime
    expires_at: datetime
    used_at: datetime | None
    cancelled_at: datetime | None


class OpsEmail(BaseModel):
    at: datetime
    template: str
    subject: str
    status: str
    error: str | None


class OpsPerson(BaseModel):
    """Everything ops needs about one email, whether or not it has an account."""

    email: str
    account: OpsAccount | None
    # What a trial action on this email changes: the student's own plan, their institute
    # (for an institute's team account), an offer (no account yet), or nothing (why: note).
    target: Literal["student", "institute", "offer", "none"]
    target_id: UUID | None
    note: str | None
    client: ClientRow | None
    usage: list[UsageDay]  # this person's counted actions, last 30 days
    cost: list[CostMonth]  # this person's spend, this month
    jobs: int  # jobs they own
    emails: list[OpsEmail]  # last 10 sent to this address
    offers: list[OpsOffer]
    history: list[HistoryRow]  # console changes on them or their institute


class OpsLookup(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class OpsTrialInput(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    action: Literal["start", "extend", "end"]
    days: int | None = Field(default=None, ge=1, le=90)
    reason: str = Field(min_length=3, max_length=500)


class OpsDay(BaseModel):
    day: date
    signups: int  # students on their own
    institute_students: int  # joined with an institute code
    verified: int
    institutes: int  # new institutes
    trials_started: int
    trials_ended: int
    paid_started: int  # holders on their first paid plan (upgrades between paid plans don't count)
    active: int  # accounts that signed in or used a meter
    jobs_added: int
    match_checks: int
    open_search: int
    rechecks: int
    model_calls: int
    model_errors: int
    model_cost_usd: float
    emails_sent: int
    emails_failed: int


class OpsDaily(BaseModel):
    timezone: str
    days: list[OpsDay]  # newest first
    trials_ending: list[ClientRow]  # in the next 3 days
    new_clients: list[ClientRow]  # last 7 days
    unverified: list[OpsAccount]  # signed up over a day ago, not confirmed (last 14 days)
