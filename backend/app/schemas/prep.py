"""API shapes for interview-prep packs (news and videos gathered for a job)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.rubric import COMPANY_MAX

PrepStatus = Literal["none", "queued", "fetching", "ready", "failed"]


# The parts of a pack a recruiter can switch off for candidates (PREP_CONTROL_SECTIONS):
# company profile, company news, role videos, skill topics, practice questions (ADR-0016).
PrepSection = Literal["company", "updates", "role", "skill", "practice"]


class PrepItem(BaseModel):
    id: UUID  # the prep_resources row: what the candidate portal reports activity against
    kind: str  # video | news
    title: str
    url: str
    source_name: str | None  # publisher or YouTube channel
    published_at: datetime | None
    thumbnail_url: str | None
    duration_seconds: int | None
    view_count: int | None


class PrepTopic(BaseModel):
    topic: str
    videos: list[PrepItem]
    news: list[PrepItem]


class CompanyFigure(BaseModel):
    amount: Decimal
    currency: str | None  # ISO code ("USD") or a currency name; None for headcounts
    as_of: str | None  # "2024", "2017-03": Wikidata figures can be years old


class CompanyProfileView(BaseModel):
    """Facts about the hiring company from Wikidata (CC0) and Wikipedia (CC BY-SA)."""

    name: str
    description: str | None
    summary: str | None  # Wikipedia's lead paragraph, plain text
    wikipedia_url: str | None
    wikidata_url: str
    website: str | None
    founded_year: int | None
    headquarters: str | None
    ceo: str | None
    industry: str | None
    employees: CompanyFigure | None
    revenue: CompanyFigure | None
    net_income: CompanyFigure | None
    stock_exchange: str | None
    ticker: str | None


ReportReason = Literal["not_relevant", "inappropriate", "misleading", "broken", "other"]
CandidatesSee = Literal["latest", "approved_older", "approved", "nothing"]


class ItemReport(BaseModel):
    """Candidates flagged this video / article (recruiter only)."""

    title: str
    url: str
    kind: str  # video | news
    count: int  # candidates who flagged it
    reasons: list[ReportReason]
    last_at: datetime
    hidden: bool  # the recruiter already removed it


class PrepReview(BaseModel):
    """What candidates see of this pack (recruiter only)."""

    required: bool  # candidates see only what the recruiter approved
    approved_at: datetime | None
    # latest: no review, the newest pack; approved: the pack shown here is approved;
    # approved_older: an older pack is approved (the newer one shown here isn't yet);
    # nothing: review is on and nothing was approved.
    candidates_see: CandidatesSee


class PrepPack(BaseModel):
    status: PrepStatus  # of the latest gathering
    updating: bool  # a newer gathering is queued or running; the content shown is older
    fetched_at: datetime | None  # when the content shown was gathered
    next_refresh_at: datetime | None  # Refresh is refused (409) before this
    company: str | None
    company_profile: CompanyProfileView | None  # None: not found, not certain, or hidden
    company_profile_hidden: bool  # the recruiter said the match was the wrong company
    company_updates: list[PrepTopic]  # key results news by theme (topic = theme, news only)
    role_videos: list[PrepItem]
    topics: list[PrepTopic]
    notes: list[str]  # why something is missing (no YouTube key, rate limited, ...)
    error_message: str | None
    review: PrepReview
    hidden: list[PrepItem]  # removed by the recruiter: shown to no candidate
    blocked: list[PrepItem]  # blocked for every job: shown to no one, ever
    reports: list[ItemReport]  # flagged by candidates, most flagged first
    # What candidates may see: nothing (shown false), or all but these sections.
    shown: bool
    hidden_sections: list[PrepSection]


class JobCompanyUpdate(BaseModel):
    """Only the fields sent are changed."""

    company: str | None = Field(default=None, max_length=COMPANY_MAX)
    company_profile_hidden: bool | None = None
    prep_review_required: bool | None = None
    prep_shown: bool | None = None  # false: candidates see no prep at all
    prep_hidden_sections: list[PrepSection] | None = Field(default=None, max_length=5)


class BlockedItem(BaseModel):
    """A video / article blocked for every job."""

    url: str
    title: str
    kind: str
    blocked_at: datetime
    blocked_by: str | None  # the team member's name
    job_title: str | None  # the job it was blocked from


class PrepItemRef(BaseModel):
    """A video or article in this job's pack, by its link."""

    url: str = Field(min_length=8, max_length=2000)
