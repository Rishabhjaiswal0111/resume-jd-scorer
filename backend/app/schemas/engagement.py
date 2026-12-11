"""API shapes for the candidate prep portal and the recruiter's engagement drill-down.

Portal (public, by invite token): the pack, and the activity the page reports.
Recruiter: per job (who engaged, what was watched), per application (sections, videos,
articles, every visit's timeline). Durations are whole seconds.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.prep import CompanyProfileView, PrepItem, PrepTopic, ReportReason

MAX_EVENTS = 200
MAX_REPORTED_SECONDS = 120  # one report covers ~15 s; anything above is clamped

EventType = Literal[
    "open",
    "active",
    "section",
    "click",
    "link_open",
    "news_open",
    "news_return",
    "video_play",
    "video_pause",
    "video_end",
    "video_watch",
]
TrackSection = Literal["intro", "company", "updates", "role", "skill"]
Device = Literal["phone", "tablet", "desktop"]


# ---------------------------------------------------------------- portal


class PortalPack(BaseModel):
    """The material only. A separate shape from the recruiter's PrepPack on purpose: new
    recruiter fields never reach candidates by accident (no notes, errors, refresh
    timing or the "wrong company" switch)."""

    fetched_at: datetime | None
    company: str | None
    company_profile: CompanyProfileView | None
    company_updates: list[PrepTopic]
    role_videos: list[PrepItem]
    topics: list[PrepTopic]


class ItemFlag(BaseModel):
    """The candidate reports a video / article ("Report this")."""

    item_id: UUID
    reason: ReportReason


class PortalView(BaseModel):
    """What the candidate sees. Nothing about how they were assessed, other candidates
    or the recruiter."""

    job_title: str
    company: str | None
    first_name: str | None
    off: bool = False  # the team chose not to share prep material for this job
    pack: PortalPack
    # Parts the plan doesn't include ("videos" on Free), shown as "On Standard".
    locked: list[str] = []


class PortalEvent(BaseModel):
    id: UUID  # made by the page: a report sent twice is stored once
    type: EventType
    at: datetime
    section: TrackSection | None = None
    topic: str | None = Field(default=None, max_length=200)
    label: str | None = Field(default=None, max_length=500)  # trimmed to 120 when stored
    item_id: UUID | None = None  # a PrepItem.id from this job's pack
    seconds: float | None = Field(default=None, ge=0)
    position: float | None = Field(default=None, ge=0)


class PortalReport(BaseModel):
    visit_id: UUID
    # The page's clock when it sent this report: event times are re-based on the server
    # clock as now - (sent_at - event.at), so a wrong device clock doesn't matter.
    sent_at: datetime
    device: Device | None = None
    events: list[PortalEvent] = Field(max_length=MAX_EVENTS)


# ---------------------------------------------------------------- recruiter


class InviteView(BaseModel):
    # Only in the response that made the link (only its hash is stored): the page builds
    # {origin}/prep/{token} and shows it once. Afterwards None.
    token: str | None
    created_at: datetime
    expires_at: datetime
    status: Literal["active", "expired", "revoked"]
    first_opened_at: datetime | None
    last_seen_at: datetime | None


class EngagementBrief(BaseModel):
    """One application's activity in a line (candidate list column, job table)."""

    invited: bool
    opened_at: datetime | None
    last_active_at: datetime | None
    visits: int
    active_seconds: int
    videos_watched: int  # distinct videos played
    video_seconds: int
    articles_opened: int  # distinct articles
    # Interview practice (ADR-0016): questions ticked practised, of those the job offers
    # (None: the job has no ready question set). Counts only; notes stay private.
    practised: int = 0
    practice_total: int | None = None


class SectionTime(BaseModel):
    section: TrackSection
    topic: str | None
    seconds: int


class VideoActivity(BaseModel):
    title: str
    url: str
    topic: str | None
    duration_seconds: int | None
    plays: int
    watched_seconds: int
    furthest_percent: int | None  # None when the video's length is unknown
    finished: bool
    last_at: datetime


class ArticleActivity(BaseModel):
    title: str
    url: str
    topic: str | None
    source_name: str | None
    opens: int
    away_seconds: int  # time off the page after opening it: a rough reading time
    last_at: datetime


class TimelineEvent(BaseModel):
    at: datetime
    type: EventType
    title: str | None  # the video / article, or what was clicked
    section: TrackSection | None
    topic: str | None
    seconds: int | None
    percent: int | None


class VisitView(BaseModel):
    id: UUID
    started_at: datetime
    last_seen_at: datetime
    active_seconds: int
    device: Device | None
    events: list[TimelineEvent]  # the visit's clicks, plays and opens; time reports rolled up
    events_truncated: bool


class CandidateEngagement(BaseModel):
    invite: InviteView | None
    summary: EngagementBrief
    sections: list[SectionTime]
    videos: list[VideoActivity]
    articles: list[ArticleActivity]
    visits: list[VisitView]  # newest first


class CandidateEngagementRow(BaseModel):
    job_candidate_id: UUID
    name: str
    email: str | None = None  # applied from their own account
    program: str | None = None
    engagement: EngagementBrief


class ItemReach(BaseModel):
    """A video or article across the job's candidates."""

    title: str
    url: str
    kind: str  # video | news
    topic: str | None
    candidates: int
    seconds: int  # watched (video) or away (news), all candidates


class JobEngagement(BaseModel):
    candidates: int
    invited: int
    opened: int
    engaged: int  # played a video or opened an article
    active_seconds: int
    sections: list[SectionTime]
    top_videos: list[ItemReach]
    top_articles: list[ItemReach]
    rows: list[CandidateEngagementRow]  # invited candidates, most active first
