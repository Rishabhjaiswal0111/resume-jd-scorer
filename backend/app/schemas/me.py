"""What a candidate's own account sees (docs/adr/0015). Separate shapes from the team's on
purpose: nothing about other candidates, the recruiter, cost, the model, or the team's
screening notes reaches a candidate by a new field on a shared model."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.openings import BoardOpening, FacetOption

MatchStatus = Literal["queued", "scoring", "scored", "failed"]


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    # Their institute's code (joins it); without one the student is on their own plan.
    invite_code: str | None = Field(default=None, max_length=16)
    # Their programme from GET /programs?code=... (required while the institute has any).
    program_id: UUID | None = None
    college: str | None = Field(default=None, max_length=200)
    # A classmate's invite code: both get extra jobs once this email is confirmed.
    referral_code: str | None = Field(default=None, max_length=16)


class MyProfile(BaseModel):
    name: str
    email: str
    program_id: UUID | None
    program: str | None


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    program_id: UUID | None = None


class ResumePreview(BaseModel):
    """One of my resumes as we read it: what the match check sees."""

    id: UUID
    filename: str
    page_count: int
    text: str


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


# ---------------------------------------------------------------- the student's own flow
# (docs/adr/0018, docs/plan-plans-limits-admin-console.md §6)

TrackerStatus = Literal["saved", "applied", "interview", "offer", "rejected"]


class Readiness(BaseModel):
    """Ready for this job? From data we have: match, prep opened, practice done."""

    level: Literal["ready", "almost", "not_yet"]
    next_step: str
    matched: bool
    prep_opened: bool
    practised: int
    practice_total: int


class CompanyChoice(BaseModel):
    key: str
    name: str
    sector: str
    new_this_week: int  # openings found in the last 7 days
    fresher_this_week: int  # of them, entry level or internships
    followed: bool


class Follows(BaseModel):
    companies: list[CompanyChoice]  # most fresher jobs this week first
    followed: list[str]
    limit: int | None  # None: no limit (and the feed shows every company)
    next_change_at: datetime | None  # Free: once a week


class FollowInput(BaseModel):
    company_keys: list[str] = Field(max_length=200)


class FeedOpening(BoardOpening):
    # Named skills (app/openings/skills.py): a keyword hint, never a score.
    fit: Literal["many", "some", "few"] | None
    missing_skills: list[str]  # the ones the job wants most that the resume doesn't name
    added_job_id: UUID | None  # already in My jobs
    from_open_search: bool


class Feed(BaseModel):
    openings: list[FeedOpening]
    delayed_hours: int  # 0: as soon as found
    all_companies: bool
    followed: int
    total: int  # openings under these filters (more than are shown)
    # Filter choices with counts under the other filters (as on the Openings page).
    families: list[FacetOption]
    cities: list[FacetOption]
    seniorities: list[FacetOption]


class AddJobInput(BaseModel):
    """One of: an opening (from the feed or an Open Search result) or a pasted JD."""

    opening_id: UUID | None = None
    title: str | None = Field(default=None, max_length=200)
    company: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=50000)
    resume_id: UUID | None = None


class TrackedJob(BaseModel):
    job_id: UUID
    title: str
    company: str | None
    opening_id: UUID | None
    url: str | None
    closes_at: datetime | None
    source: Literal["opening", "pasted"]
    job_status: str  # pending | parsing | ready | failed (reading the JD)
    match: MatchBrief | None
    tracker_status: TrackerStatus | None
    readiness: Readiness
    added_at: datetime


class TrackedJobs(BaseModel):
    jobs: list[TrackedJob]
    has_resume: bool


class TrackedJobDetail(TrackedJob):
    description: str | None
    match_detail: MatchView | None
    prep_available: bool


class TrackerInput(BaseModel):
    status: TrackerStatus | None


class OpenSearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=120)


class OpenSearchResult(BaseModel):
    query: str
    cached: bool  # someone ran it in the last hours: it cost nothing
    credits: int
    openings: list[FeedOpening]


class Gap(BaseModel):
    requirement: str
    jobs: int  # how many of your checked jobs ask for it and your resume doesn't show
    job_titles: list[str]


class Gaps(BaseModel):
    gaps: list[Gap]
    jobs_checked: int
    locked: int  # more gaps on Standard
