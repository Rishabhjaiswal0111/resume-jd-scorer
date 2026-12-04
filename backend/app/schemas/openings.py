"""Job openings API shapes (docs/adr/0012).

Text in these shapes comes from companies' careers sites: plain text only, shown as text.
The public board shapes carry nothing about the account or how openings were chosen.
"""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.openings import jsearch


class FacetOption(BaseModel):
    key: str
    label: str
    count: int


class OpeningFacets(BaseModel):
    """Counts under the current filters, each ignoring its own filter (so the other
    choices in a dropdown still show how many they would give)."""

    tracks: list[FacetOption]
    families: list[FacetOption]
    sectors: list[FacetOption]
    companies: list[FacetOption]
    cities: list[FacetOption]
    seniorities: list[FacetOption]
    mba: int  # openings whose description mentions an MBA / PGDM
    origins: list[FacetOption]  # the two lists: companies | global (counts for the tabs)


class OpeningItem(BaseModel):
    id: UUID
    title: str
    company: str
    company_key: str
    sector: str
    location: str  # normalised: "Bengaluru, Pune", "Remote", ...
    cities: list[str]
    posted_at: datetime
    url: str
    role_family: str
    role_family_label: str
    tracks: list[str]
    seniority: str
    seniority_label: str
    mentions_mba: bool | None  # None: description not read yet
    published: bool
    manual: bool  # added by hand by the team, not read from a careers site
    origin: str  # careers (a company's careers site) | manual (added by hand) | global
    publisher: str | None  # Global search: the job board it was posted on ("LinkedIn")
    closes_at: datetime | None  # last moment to apply, where the site gives it
    closed: bool
    # Why closed: gone_from_site | closed_by_team | past_closing_date; None when open.
    closed_reason: str | None
    job_id: UUID | None  # a job made from this opening in your workspace


class OpeningDetail(OpeningItem):
    department: str | None
    employment_type: str | None
    description: str | None
    description_error: str | None  # the careers site didn't answer; try again later
    added_by: str | None  # manual openings: who added it
    can_edit: bool  # manual openings: you added it, or you're an admin


class OpeningInput(BaseModel):
    """An opening added by hand: one the team heard of directly (a referral, a mail from
    a company's HR, a campus drive). Candidates apply through `url`."""

    title: str = Field(min_length=3, max_length=200)
    company: str = Field(min_length=2, max_length=120)
    sector: str = Field(min_length=2, max_length=80)
    location: str = Field(min_length=2, max_length=200)
    url: str = Field(min_length=8, max_length=2000)  # where candidates apply
    employment_type: str | None = Field(default=None, max_length=40)
    department: str | None = Field(default=None, max_length=120)
    closes_on: date  # the last day to apply
    description: str = Field(min_length=50, max_length=20_000)


class OpeningCreate(OpeningInput):
    publish: bool = True  # also put it on your candidate jobs page


class SyncCompany(BaseModel):
    company_key: str
    company: str
    source: str
    status: str
    found: int
    added: int
    closed: int
    complete: bool
    requests: int
    duration_ms: int
    error_code: str | None


class SyncStatus(BaseModel):
    id: UUID
    status: str
    trigger: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    max_age_days: int
    companies: int  # to read (set when it starts)
    companies_done: int  # read so far: the progress while running
    companies_failed: int
    seen: int
    added: int
    closed: int
    requests: int
    next_allowed_at: datetime | None  # "Sync latest data" works again from this time
    results: list[SyncCompany] = Field(default_factory=list)


class BoardInfo(BaseModel):
    token: str
    title: str
    count: int


class OpeningList(BaseModel):
    items: list[OpeningItem]
    total: int
    facets: OpeningFacets
    max_age_days: int
    companies_enabled: int
    sync: SyncStatus | None
    board: BoardInfo


class BoardUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class OpeningJob(BaseModel):
    job_id: UUID


# ---------------------------------------------------------------- public board


class BoardOpening(BaseModel):
    id: UUID
    title: str
    company: str
    sector: str
    location: str
    posted_at: datetime
    url: str
    role_family_label: str
    seniority_label: str
    mentions_mba: bool | None
    closes_at: datetime | None
    closed: bool
    closed_reason: str | None


class BoardOpeningDetail(BoardOpening):
    description: str | None


class BoardView(BaseModel):
    title: str
    openings: list[BoardOpening]


# ---------------------------------------------------------------- company list (admin)


class CompanyFields(BaseModel):
    """What an admin sets for a company. Which identifiers are needed depends on the
    source (see app/openings/companies.toml); the server checks them."""

    name: str = Field(min_length=1, max_length=120)
    sector: str = Field(min_length=1, max_length=80)
    source: str
    enabled: bool = True
    board: str | None = Field(default=None, max_length=120)
    tenant: str | None = Field(default=None, max_length=120)
    pod: str | None = Field(default=None, max_length=10)
    site: str | None = Field(default=None, max_length=120)
    host: str | None = Field(default=None, max_length=200)
    keywords: list[str] | None = Field(default=None, max_length=10)
    max_openings: int | None = Field(default=None, ge=1, le=1000)
    max_pages: int | None = Field(default=None, ge=1, le=50)
    assume_region: bool = False
    careers_url: str | None = Field(default=None, max_length=500)  # shown link; derived if empty
    notes: str | None = Field(default=None, max_length=1000)


class CompanyCreate(CompanyFields):
    key: str | None = Field(default=None, max_length=64)  # from the name when left out


class FetchSummary(BaseModel):
    """One read of a company's careers site."""

    at: datetime
    trigger: str  # cli | api | auto (a full sync) or check (this company only)
    status: str  # ok | failed | skipped (no key, no credits left)
    found: int
    added: int
    closed: int
    complete: bool
    requests: int
    duration_ms: int
    details: int | None  # descriptions read in that run
    details_ms: int | None
    error_code: str | None
    error_message: str | None
    # Global search: credits the run spent and pages served from the cache (free).
    credits: int | None = None
    cached_pages: int | None = None


class CreditUsage(BaseModel):
    """Global search credits this calendar month (UTC): 1 credit = 1 page of 10 jobs."""

    used: int
    limit: int
    left: int
    since: datetime  # the 1st of this month
    key_set: bool  # JSEARCH_API_KEY is set; without it nothing is called
    cache_hours: float  # a page asked again within this is free
    planned: int | None = None  # this feed: the most one run costs
    next_run_at: datetime | None = None  # this feed: when the schedule runs it next


class CompanyRow(BaseModel):
    key: str
    name: str
    sector: str
    source: str
    enabled: bool
    careers_url: str
    open_openings: int  # recent and open right now
    last: FetchSummary | None
    avg_duration_ms: int | None  # successful reads, last 5
    valid: bool  # its stored settings still pass the checks
    updated_at: datetime
    updated_by: str | None  # name


class SyncRun(BaseModel):
    id: UUID
    status: str
    trigger: str
    company: str | None  # a one-company check
    started_at: datetime
    duration_ms: int | None
    companies: int
    companies_failed: int
    seen: int
    added: int
    closed: int
    requests: int
    started_by: str | None


class CompanyList(BaseModel):
    companies: list[CompanyRow]
    enabled: int
    syncs: list[SyncRun]  # newest first
    running: bool
    can_edit: bool  # admin
    sources: list[str]
    sectors: list[str]
    max_age_days: int


class CompanyDetail(CompanyRow):
    fields: CompanyFields
    history: list[FetchSummary]
    notes: str | None
    created_at: datetime
    can_edit: bool


class DetectRequest(BaseModel):
    url: str = Field(min_length=4, max_length=500)


class DetectResult(BaseModel):
    source: str
    fields: CompanyFields
    note: str
    existing: str | None  # key of a company already using these settings


class TestSample(BaseModel):
    title: str
    location: str
    posted_at: datetime
    url: str


class TestResult(BaseModel):
    ok: bool
    found: int
    complete: bool
    requests: int
    duration_ms: int
    error_code: str | None
    error_message: str | None
    sample: list[TestSample]


# ---------------------------------------------------------------- Global search (admin)


class GlobalSearchFields(BaseModel):
    """What Global search runs (docs/adr/0017): each search, each page of it, costs one
    credit (10 jobs). No experience / job-type filters: on Indian searches JSearch's own
    ones emptied or shrank the page (tested 2026-12-04, ADR-0017)."""

    enabled: bool = True
    queries: list[str] = Field(min_length=1, max_length=20)  # one search each
    pages_per_query: int = Field(default=1, ge=1, le=5)
    every_hours: int = Field(default=jsearch.EVERY_HOURS, ge=6, le=24 * 14)  # how often it runs


class GlobalSearchDetail(BaseModel):
    fields: GlobalSearchFields
    open_openings: int  # recent and open right now
    last: FetchSummary | None
    history: list[FetchSummary]  # newest first
    credits: CreditUsage
    can_edit: bool  # admin
    max_age_days: int
    updated_at: datetime
    updated_by: str | None
