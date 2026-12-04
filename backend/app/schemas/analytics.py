"""The team's analytics: what needs doing now, the combined numbers, every job and every
candidate account, and one candidate across all their applications (docs/adr/0015)."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.schemas.engagement import EngagementBrief

PrepState = Literal["shared", "needs_approval", "off", "not_ready"]
ActionKind = Literal[
    "approve_prep", "review_reports", "nudge_prep", "retry_checks", "prep_off", "no_resume"
]


class ActionItem(BaseModel):
    """One thing to do, with who it's about. `mine`: the viewer owns the job and can act
    on it there; otherwise `owner` says who can."""

    kind: ActionKind
    tone: Literal["urgent", "attention", "info"]
    title: str
    detail: str
    count: int
    job_id: UUID | None
    job_title: str | None
    mine: bool
    owner: str | None
    people: list[str]  # the first few names it's about


class TeamTotals(BaseModel):
    candidate_accounts: int
    with_resume: int
    applications: int  # checked from candidates' own accounts
    scored: int
    good_fits: int  # Strong or Possible fit
    strong_fits: int
    avg_score: str | None  # whole number, scored applications
    prep_opened: int  # applications whose prep was opened
    engaged: int  # ... and a video played or an article opened
    active_7d: int  # candidate accounts with prep activity in the last 7 days


class JobRow(BaseModel):
    job_id: UUID
    title: str
    company: str | None
    owner: str
    mine: bool
    candidates: int  # every candidate on the job
    applied: int  # from candidates' own accounts
    scored: int
    avg_score: str | None
    best_score: str | None
    good_fits: int
    prep_state: PrepState
    opened: int
    engaged: int
    open_reports: int


class CandidateRow(BaseModel):
    user_id: UUID
    name: str
    email: str
    program_id: UUID | None
    program: str | None
    signed_up_at: datetime
    resumes: int
    applications: int
    scored: int
    best_score: str | None
    best_verdict: str | None
    best_job: str | None
    visits: int
    active_seconds: int
    videos: int
    articles: int
    last_active_at: datetime | None


class ProgramRow(BaseModel):
    """One programme's students (program_id None: those without one) and how their
    applications went: matched, then prepared."""

    program_id: UUID | None
    name: str
    students: int  # accounts in it (on a job: those who applied to it)
    applications: int
    scored: int
    avg_score: str | None
    good_fits: int
    opened: int  # applications whose prep was opened
    engaged: int  # ... and a video played or an article opened
    active_seconds: int


class TeamAnalytics(BaseModel):
    totals: TeamTotals
    actions: list[ActionItem]
    jobs: list[JobRow]
    candidates: list[CandidateRow]
    programs: list[ProgramRow]  # every programme on the list, then "No programme"


class JobApplicant(BaseModel):
    job_candidate_id: UUID
    user_id: UUID
    name: str
    email: str
    program_id: UUID | None
    program: str | None
    status: str
    score: str | None
    verdict: str | None
    engagement: EngagementBrief


class JobAnalytics(BaseModel):
    """One job: its applicants by programme (who matched, who prepared), then each one."""

    job: JobRow
    programs: list[ProgramRow]  # programmes with applicants, most engaged first
    applicants: list[JobApplicant]


class ProfileResume(BaseModel):
    filename: str
    uploaded_at: datetime
    is_default: bool


class CandidateApplication(BaseModel):
    job_candidate_id: UUID
    job_id: UUID
    job_title: str
    company: str | None
    owner: str
    mine: bool  # open it on the job page (the team member's own job)
    status: str
    score: str | None
    verdict: str | None
    summary: str | None
    resume_filename: str
    checked_at: datetime
    prep_state: PrepState
    engagement: EngagementBrief


class CandidateProfile(BaseModel):
    user_id: UUID
    name: str
    email: str
    program: str | None
    signed_up_at: datetime
    resumes: list[ProfileResume]
    applications: list[CandidateApplication]
    visits: int
    active_seconds: int
    videos: int
    articles: int
    last_active_at: datetime | None
