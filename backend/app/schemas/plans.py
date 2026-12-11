"""What a student or an institute's team sees of their plan (docs/adr/0018)."""

from datetime import datetime

from pydantic import BaseModel


class MeterView(BaseModel):
    meter: str  # job_added | open_search | match_check | publish
    used: int
    limit: int | None  # None: no limit
    left: int | None
    resets_at: datetime | None
    mine: int | None = None  # institute students: their own checks this month
    my_cap: int | None = None  # institute students: the cap the institute set


class MyPlan(BaseModel):
    plan: str  # shown name: Free | Trial | Standard | Intensive | Platform
    code: str
    status: str  # trial | active | suspended | ended
    status_reason: str | None
    trial_ends_at: datetime | None
    period_end: datetime | None
    institute: str | None  # the plan is the institute's
    features: dict[str, bool]
    limits: dict[str, int]
    meters: list[MeterView]
    email_verified: bool
    referral_code: str | None


class StaffMember(BaseModel):
    id: str
    name: str
    email: str
    role: str


class StudentUsage(BaseModel):
    id: str
    name: str
    email: str
    program: str | None
    checks: int  # match checks this month


class InstituteOverview(BaseModel):
    name: str
    invite_code: str | None  # only the institute's admin sees it
    plan: MyPlan
    seats_used: int
    seats: int | None
    staff_used: int
    staff_limit: int | None
    per_student_cap: int | None
    staff: list[StaffMember]
    students: list[StudentUsage]  # most checks first
    warning: str | None  # "80% of this month's checks used"


class StaffInput(BaseModel):
    email: str
    name: str
    password: str
    role: str = "recruiter"


class CapInput(BaseModel):
    per_student_cap: int | None


class PlanOffer(BaseModel):
    """A student plan as offered now (the newest version that isn't retired)."""

    code: str
    name: str
    price_paise: int  # a month, before GST; 0 for Free
    limits: dict[str, int]
    features: dict[str, bool]
    current: bool
