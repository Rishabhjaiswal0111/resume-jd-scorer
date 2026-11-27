"""What a candidate's own account sees (docs/adr/0015). Separate shapes from the team's on
purpose: nothing about other candidates, the recruiter, cost, the model, or the team's
screening notes reaches a candidate by a new field on a shared model."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.openings import BoardOpening

MatchStatus = Literal["queued", "scoring", "scored", "failed"]


PROGRAM_MAX = 120


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    # Degree / programme, e.g. "MBA 2027 · Marketing": the hiring team sees it.
    program: str | None = Field(default=None, max_length=PROGRAM_MAX)


class MyProfile(BaseModel):
    name: str
    email: str
    program: str | None


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    program: str | None = Field(default=None, max_length=PROGRAM_MAX)


class MyResume(BaseModel):
    id: UUID
    filename: str
    uploaded_at: datetime
    headline: str | None
    is_default: bool
    jobs: int  # jobs checked with it


class MatchRequest(BaseModel):
    """Which of my resumes to check this job with (None: my default)."""

    resume_id: UUID | None = None


class MatchBrief(BaseModel):
    status: MatchStatus
    score: str | None  # whole number 0-100 once scored
    verdict: str | None
    checked_at: datetime


class MyJob(BoardOpening):
    match: MatchBrief | None  # None: not checked yet


class MyJobs(BaseModel):
    jobs: list[MyJob]
    has_resume: bool


class MatchRequirement(BaseModel):
    name: str
    importance: str  # high | normal
    outcome: Literal["met", "partly", "missing", "unclear"]  # unclear: the resume doesn't say
    found: str  # what the resume shows for it


class MatchView(MatchBrief):
    """The candidate's own result: what they meet and miss, in plain words."""

    summary: str | None
    strengths: list[str]
    gaps: list[str]
    requirements: list[MatchRequirement]
    resume_id: UUID | None  # the library entry it was checked with
    resume_filename: str
    message: str | None  # why it failed, in candidate language


class MyJobDetail(MyJob):
    description: str | None
    match_detail: MatchView | None
    # Prep can be opened (the team hasn't switched it off for this job or for you).
    prep_available: bool
