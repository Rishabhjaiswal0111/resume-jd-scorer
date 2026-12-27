"""ORM models (docs/PLAN.md §6 and §8).

Import every model here so Alembic autogenerate sees it.
Enum-like columns are TEXT + CHECK constraints (cheaper to evolve than PG enums).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.call_context import TRIGGERS as CALL_TRIGGERS
from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

MONEY = Numeric(12, 8)

DOCUMENT_KINDS = ("jd", "resume")
RUN_STATUSES = (
    "created",
    "extracting",
    "parsing_jd",
    "evaluating",
    "scoring",
    "completed",
    "failed",
)
LLM_PURPOSES = ("jd_parse", "evaluate", "repair", "eval", "practice", "resume_fix")
LLM_CALL_STATUSES = ("success", "invalid_output", "error")


def _in(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("kind", "sha256", name="uq_documents_kind_sha256"),
        CheckConstraint(_in("kind", DOCUMENT_KINDS), name="kind"),
    )

    kind: Mapped[str] = mapped_column(String(16))
    original_filename: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(Text)
    page_count: Mapped[int] = mapped_column(Integer)
    extractor: Mapped[str] = mapped_column(String(32))
    text_storage_key: Mapped[str] = mapped_column(Text)
    char_count: Mapped[int] = mapped_column(Integer)
    is_scanned: Mapped[bool] = mapped_column(Boolean, default=False)
    # Wall time to turn the upload into text (PDF extraction or pasted-text normalisation).
    extraction_ms: Mapped[int | None] = mapped_column(Integer)


class Rubric(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rubrics"
    __table_args__ = (
        UniqueConstraint("jd_document_id", "version", name="uq_rubrics_jd_document_id_version"),
    )

    jd_document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(Text)
    core_requirement: Mapped[str] = mapped_column(Text)
    role_summary: Mapped[str] = mapped_column(Text)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    prompt_version: Mapped[str] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(Text)
    # use_alter: rubrics <-> llm_calls reference each other.
    llm_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("llm_calls.id", use_alter=True, name="fk_rubrics_llm_call_id_llm_calls")
    )
    created_by: Mapped[str] = mapped_column(String(64), default="llm")
    # Wall time of the whole JD-parse step (model call(s), repair, validation).
    parse_ms: Mapped[int | None] = mapped_column(Integer)
    # jd_parse.v4+: the hiring company and its industry as the JD states them (NULL before).
    company: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)


class ScoringRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "scoring_runs"
    __table_args__ = (CheckConstraint(_in("status", RUN_STATUSES), name="status"),)

    # Nullable: a run exists from the first step (PLAN.md §4) and these are filled in as
    # extraction / JD parsing complete, so failures at those steps are still recorded.
    jd_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"))
    resume_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id"), index=True
    )
    rubric_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rubrics.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="created", index=True)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    breakdown: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    pros: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    cons: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    role_overlap: Mapped[str | None] = mapped_column(Text)
    core_demonstration: Mapped[str | None] = mapped_column(Text)
    # Validated LLM evaluation (after repair). Replay recomputes the score from this alone.
    evaluation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(String(64))
    engine_version: Mapped[str] = mapped_column(String(32))
    llm_cost_usd: Mapped[Decimal | None] = mapped_column(MONEY)
    rubric_cost_share_usd: Mapped[Decimal | None] = mapped_column(MONEY)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # Per-step wall times in ms, e.g. {"extract_resume_ms", "jd_parse_ms", "redact_ms",
    # "evaluate_ms", "score_ms", "total_ms"}; also written for failed runs (up to the failure).
    timings: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    replay_of_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scoring_runs.id"))


class CriterionEvaluation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "criterion_evaluations"
    __table_args__ = (
        UniqueConstraint("run_id", "criterion_key", name="uq_criterion_evaluations_run_key"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scoring_runs.id", ondelete="CASCADE"), index=True
    )
    criterion_key: Mapped[str] = mapped_column(String(128))
    operator: Mapped[str] = mapped_column(String(32))
    importance: Mapped[str] = mapped_column(String(16))
    outcome: Mapped[str] = mapped_column(String(32))
    llm_outcome: Mapped[str] = mapped_column(String(32))
    evidence_strength: Mapped[str] = mapped_column(String(32))
    candidate_value: Mapped[str] = mapped_column(Text)
    reasoning: Mapped[str] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    earned: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    was_forced_fail: Mapped[bool] = mapped_column(Boolean, default=False)


class LLMCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Cost ledger: one row per LLM attempt (success, failure or cache hit). PLAN.md §8."""

    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint(_in("purpose", LLM_PURPOSES), name="purpose"),
        CheckConstraint(_in("status", LLM_CALL_STATUSES), name="status"),
        Index("ix_llm_calls_request_hash_status", "request_hash", "status"),
    )

    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scoring_runs.id"), index=True)
    rubric_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rubrics.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(String(64))
    request_hash: Mapped[str] = mapped_column(String(64))

    input_tokens: Mapped[int | None] = mapped_column(Integer)
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer)
    # Anthropic prompt-cache writes, billed at 1.25x input (migration 0003).
    cache_write_tokens: Mapped[int | None] = mapped_column(Integer)

    price_input_per_m: Mapped[Decimal | None] = mapped_column(MONEY)
    price_cached_per_m: Mapped[Decimal | None] = mapped_column(MONEY)
    price_output_per_m: Mapped[Decimal | None] = mapped_column(MONEY)
    model_price_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_prices.id"))

    # NULL only when the price was missing (PRICE_MISSING); 0 for cache hits and failed
    # attempts that returned no usage.
    cost_usd: Mapped[Decimal | None] = mapped_column(MONEY)
    provider_reported_cost_usd: Mapped[Decimal | None] = mapped_column(MONEY)
    cost_delta_usd: Mapped[Decimal | None] = mapped_column(
        MONEY, Computed("provider_reported_cost_usd - cost_usd", persisted=True)
    )
    provider_request_id: Mapped[str | None] = mapped_column(Text)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    cache_source_call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("llm_calls.id"))

    status: Mapped[str] = mapped_column(String(16))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    request_key: Mapped[str | None] = mapped_column(Text)
    response_key: Mapped[str | None] = mapped_column(Text)
    # Who and why (ADR-0011): from the call context; NULL on rows older than migration 0017.
    trigger: Mapped[str | None] = mapped_column(String(32))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )


class ApiCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One request to an outside service (not the LLM: see llm_calls), with who and why
    (ADR-0011). Written in its own short transaction after the response. Secrets (the API
    key) are never stored: only the path and a few named parameters."""

    __tablename__ = "api_calls"
    __table_args__ = (
        CheckConstraint(_in("trigger", CALL_TRIGGERS), name="trigger"),
        Index("ix_api_calls_created_at", "created_at"),
        Index("ix_api_calls_service_created_at", "service", "created_at"),
    )

    service: Mapped[str] = mapped_column(String(64))  # youtube, google_news, wikimedia, host
    operation: Mapped[str] = mapped_column(String(120))  # search.list, videos.list, rss_search
    method: Mapped[str] = mapped_column(String(8))
    host: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    status_code: Mapped[int | None] = mapped_column(Integer)  # NULL: no answer (timeout, ...)
    outcome: Mapped[str] = mapped_column(String(64))  # ok, http_404, quotaExceeded, timeout
    units: Mapped[int | None] = mapped_column(Integer)  # YouTube quota units (NULL: none)
    duration_ms: Mapped[int] = mapped_column(Integer)
    trigger: Mapped[str] = mapped_column(String(32))
    origin: Mapped[str | None] = mapped_column(Text)  # route, "worker", "cli:<command>"
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    prep_fetch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prep_fetches.id", ondelete="SET NULL"), index=True
    )
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class ModelPrice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """USD per 1M tokens, valid on [effective_from, effective_to)."""

    __tablename__ = "model_prices"
    __table_args__ = (
        UniqueConstraint(
            "provider", "model", "effective_from", name="uq_model_prices_provider_model_from"
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range"
        ),
    )

    provider: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(Text)
    input_per_m: Mapped[Decimal] = mapped_column(MONEY)
    cached_input_per_m: Mapped[Decimal] = mapped_column(MONEY)
    output_per_m: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- accounts and workspace
# (docs/plan-jobs-and-search.md). Ownership lives here; documents / rubrics / runs stay
# content-addressed and shared, reached only through an owned job or candidate.

JOB_STATUSES = ("pending", "parsing", "ready", "failed")
JOB_CANDIDATE_STATUSES = ("queued", "scoring", "scored", "failed")
# applied: the candidate checked their own match from their account.
JOB_CANDIDATE_SOURCES = ("upload", "search", "applied")
TRACKER_STATUSES = ("saved", "applied", "interview", "offer", "rejected")
PREP_FETCH_STATUSES = ("queued", "fetching", "ready", "failed")
PREP_KINDS = ("video", "news")
# Candidate-portal activity (docs/adr/0009). Durations are sent by the page, in seconds.
PREP_EVENT_TYPES = (
    "open",  # the page ran its script (link scanners that only GET the link don't count)
    "active",  # seconds the candidate was on the page and active since the last report
    "section",  # seconds a section was in the middle of the screen
    "click",  # any button or link (label)
    "link_open",  # an external link other than an article (company site, Wikipedia)
    "news_open",  # an article opened in a new tab
    "news_return",  # back on the page after an article: seconds away (rough reading time)
    "video_play",
    "video_pause",
    "video_end",
    "video_watch",  # seconds played since the last report, and the furthest position
)
PREP_TRACK_SECTIONS = ("intro", "company", "updates", "role", "skill")
PREP_REPORT_REASONS = ("not_relevant", "inappropriate", "misleading", "broken", "other")
PREP_SECTIONS = ("company", "skill", "role")
# What a recruiter can switch off for candidates: company profile, company news, role
# videos, skill topics (the portal's section names).
PREP_CONTROL_SECTIONS = ("company", "updates", "role", "skill", "practice")
PRACTICE_SET_STATUSES = ("queued", "generating", "ready", "failed")
COMPANY_PROFILE_STATUSES = ("found", "not_found", "failed")


# admin: everything a recruiter can do, and changes what every account shares (the openings
# company list, starting a gathering). recruiter: the team's workspace. candidate: signs up
# themself; sees only published jobs, their own match and the prep the team approved.
# admin is the platform admin (us): the /admin console, every institute, the shared openings
# list. org_admin: an institute's head (its staff, seats, usage). recruiter: institute staff.
USER_ROLES = ("admin", "org_admin", "recruiter", "candidate")
STAFF_ROLES = ("admin", "org_admin", "recruiter")


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An institute (placement cell) that buys for its students (docs/adr/0018). Its staff,
    students, programmes and published jobs belong to it; the openings catalogue is shared.
    Students whose college hasn't bought have no organisation."""

    __tablename__ = "organizations"
    __table_args__ = (UniqueConstraint("invite_code", name="uq_organizations_invite_code"),)

    name: Mapped[str] = mapped_column(Text)
    # Students join with it at sign-up (upper-case letters and digits).
    invite_code: Mapped[str] = mapped_column(String(16))
    logo_url: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)  # ours, never shown to the institute
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True)
    )


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A team account (admin / recruiter) or a candidate's own account (docs/adr/0015)."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        CheckConstraint(_in("role", USER_ROLES), name="role"),
    )

    email: Mapped[str] = mapped_column(String(320))  # stored lower-case
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # admin: may change what every account shares (the openings company list).
    role: Mapped[str] = mapped_column(String(16), default="recruiter", server_default="recruiter")
    # candidate: their default resume (what "Check my match" uses unless they pick another
    # from candidate_resumes for a job).
    resume_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id"))
    # candidate: their programme from the team's list (shown to the team; analytics groups
    # by it). Loaded with the user: `program` is its name.
    program_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("programs.id"), index=True)
    program_ref: Mapped["Program | None"] = relationship(foreign_keys=[program_id], lazy="joined")
    # The institute (docs/adr/0018). NULL: a platform admin, or a student on their own plan.
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), index=True
    )
    # Set when the sign-up email code was entered. Trials and counted actions need it.
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The student's college as typed at sign-up (institute leads in the admin console).
    college: Mapped[str | None] = mapped_column(Text)
    # Invite a classmate: who invited this account, and whether both were credited.
    referral_code: Mapped[str | None] = mapped_column(String(16), unique=True)
    referred_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    referral_credited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Free students may change their followed companies once a week.
    follows_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def program(self) -> str | None:
        return self.program_ref.name if self.program_ref is not None else None


class Program(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A programme candidates belong to, e.g. "MBA 2027 · Marketing" (docs/adr/0015).
    Kept by the team; a candidate picks one at sign-up."""

    __tablename__ = "programs"
    __table_args__ = (
        Index(
            "uq_programs_organization_id_lower_name",
            "organization_id",
            text("lower(name)"),
            unique=True,
        ),
    )

    name: Mapped[str] = mapped_column(Text)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    # use_alter: users -> programs -> users is a cycle; this side is added last.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL", use_alter=True)
    )


class CandidateResume(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A resume in a candidate account's library. One is the default (users.
    resume_document_id); a job can be checked with any of them."""

    __tablename__ = "candidate_resumes"
    __table_args__ = (
        UniqueConstraint("user_id", "document_id", name="uq_candidate_resumes_user_id_document_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"))


class UserSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A signed-in browser. The cookie holds a random token; only its SHA-256 is stored."""

    __tablename__ = "user_sessions"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_user_sessions_token_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A job description in someone's workspace. Parsed into a rubric in the background."""

    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("owner_id", "jd_document_id", name="uq_jobs_owner_id_jd_document_id"),
        CheckConstraint(_in("status", JOB_STATUSES), name="status"),
        Index("ix_jobs_owner_id_created_at", "owner_id", "created_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    jd_document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"))
    title: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    rubric_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rubrics.id"))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # JD parse lifecycle: queue wait = started - queued, parse time = finished - started.
    parse_queued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    parse_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    parse_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Used for interview-prep news. Prefilled from the rubric; the recruiter can edit it.
    company: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)
    # The recruiter said the matched company profile is the wrong company: don't show it.
    company_profile_hidden: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    # Candidates see a pack only after the recruiter approved it (on by default). They see
    # the approved gathering, even after a newer one, until that one is approved too.
    prep_review_required: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    prep_approved_fetch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prep_fetches.id", ondelete="SET NULL", use_alter=True)
    )
    prep_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What candidates may see of the pack: nothing at all (prep_shown false), or every
    # section except these (PREP_CONTROL_SECTIONS). The recruiter always sees it all.
    prep_shown: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    prep_hidden_sections: Mapped[list[str]] = mapped_column(
        ARRAY(String(16)), default=list, server_default="{}"
    )
    # Made from a gathered job opening (docs/adr/0012); kept if the opening goes.
    opening_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("openings.id", ondelete="SET NULL", use_alter=True), index=True
    )
    # False: gather the pack without video searches (a Free student's own job; the YouTube
    # quota is shared by every client).
    prep_videos: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")


class Candidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A resume in someone's candidate database, searchable by its text."""

    __tablename__ = "candidates"
    __table_args__ = (
        UniqueConstraint(
            "owner_id", "resume_document_id", name="uq_candidates_owner_id_resume_document_id"
        ),
        Index("ix_candidates_search_vector", "search_vector", postgresql_using="gin"),
        Index("ix_candidates_owner_id_created_at", "owner_id", "created_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    resume_document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"))
    name: Mapped[str] = mapped_column(Text)
    headline: Mapped[str | None] = mapped_column(Text)  # e.g. "Senior Backend Engineer · 8 years"
    search_text: Mapped[str] = mapped_column(Text)
    # Set when the candidate added themself from their account (source "applied").
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', search_text)", persisted=True)
    )


class JobCandidate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A candidate added to a job: queued -> scoring -> scored | failed."""

    __tablename__ = "job_candidates"
    __table_args__ = (
        UniqueConstraint("job_id", "candidate_id", name="uq_job_candidates_job_id_candidate_id"),
        CheckConstraint(_in("status", JOB_CANDIDATE_STATUSES), name="status"),
        CheckConstraint(_in("source", JOB_CANDIDATE_SOURCES), name="source"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    source: Mapped[str] = mapped_column(String(16), default="upload")
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scoring_runs.id"), index=True)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Scoring lifecycle (reset on retry): queue wait = started - queued,
    # scoring time = finished - started; attempts counts claims (incl. stale re-claims).
    queued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # The student's own application tracker (saved -> applied -> interview -> offer).
    tracker_status: Mapped[str | None] = mapped_column(String(16))
    tracker_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SearchEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One candidate search: what was asked, what came back, how long it took."""

    __tablename__ = "search_events"
    __table_args__ = (Index("ix_search_events_owner_id_created_at", "owner_id", "created_at"),)

    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    query: Mapped[str] = mapped_column(Text)  # first 2,000 characters
    query_chars: Mapped[int] = mapped_column(Integer)
    term_count: Mapped[int] = mapped_column(Integer)
    total_candidates: Mapped[int] = mapped_column(Integer)
    hit_count: Mapped[int] = mapped_column(Integer)
    top_match: Mapped[int | None] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)


class PrepFetch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One gathering of interview-prep material for a job: the queue row and its timings.

    queued -> fetching -> ready | failed. The latest `ready` fetch is what people see.
    """

    __tablename__ = "prep_fetches"
    __table_args__ = (
        CheckConstraint(_in("status", PREP_FETCH_STATUSES), name="status"),
        Index("ix_prep_fetches_job_id_created_at", "job_id", "created_at"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    # Phase 3: a pack tailored to one candidate's focus areas. NULL = the job's pack.
    job_candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # {"news_ms", "yt_search_ms", "yt_videos_ms", "store_ms", "news_cached", ...}
    timings: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    yt_units: Mapped[int | None] = mapped_column(Integer)  # YouTube quota spent (NULL: unknown)
    company_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("company_profiles.id", ondelete="SET NULL")
    )
    query_count: Mapped[int | None] = mapped_column(Integer)
    result_count: Mapped[int | None] = mapped_column(Integer)
    # Every search this gathering used: [{provider, query, count, error, searched_at,
    # cached}]. searched_at is when the source was really asked (a reused result keeps
    # the original time), so the cache can't keep a result fresh forever.
    searches: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # The recruiter asked for the latest (Refresh): ask every source again instead of
    # reusing stored searches; a search that fails then keeps its stored result.
    fresh: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Why it was gathered and for whom (ADR-0011); NULL on rows older than migration 0017.
    trigger: Mapped[str | None] = mapped_column(String(32))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # The 30-day video re-check (ADR-0011): not before this time (a claim, or a back-off
    # after YouTube refused). NULL = whenever its videos are due.
    recheck_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Problems that did not fail the fetch (e.g. "youtube: not_configured").
    notes: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)


class CompanyProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """What Wikidata / Wikipedia say about a company, cached per company name.

    One row per lookup (newest wins), so a profile can be re-checked after it expires and
    `not_found` is remembered too (no repeated searches for a company with no entry).
    Every figure keeps its own date: Wikidata values can be years old.
    """

    __tablename__ = "company_profiles"
    __table_args__ = (
        CheckConstraint(_in("status", COMPANY_PROFILE_STATUSES), name="status"),
        Index("ix_company_profiles_name_key_created_at", "name_key", "created_at"),
    )

    name_key: Mapped[str] = mapped_column(Text)  # company_key(): "snowflake" for "Snowflake Inc."
    status: Mapped[str] = mapped_column(String(16))
    wikidata_id: Mapped[str | None] = mapped_column(String(32))
    label: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)  # Wikipedia lead (CC BY-SA)
    wikipedia_url: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    founded_year: Mapped[int | None] = mapped_column(Integer)
    headquarters: Mapped[str | None] = mapped_column(Text)
    ceo: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)
    employees: Mapped[int | None] = mapped_column(BigInteger)
    employees_as_of: Mapped[str | None] = mapped_column(String(10))
    revenue: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    revenue_currency: Mapped[str | None] = mapped_column(String(64))
    revenue_as_of: Mapped[str | None] = mapped_column(String(10))
    net_income: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    net_income_currency: Mapped[str | None] = mapped_column(String(64))
    net_income_as_of: Mapped[str | None] = mapped_column(String(10))
    stock_exchange: Mapped[str | None] = mapped_column(Text)
    ticker: Mapped[str | None] = mapped_column(String(32))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    requests: Mapped[int | None] = mapped_column(Integer)  # Wikimedia calls made
    error_code: Mapped[str | None] = mapped_column(String(64))


class PrepResource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A news article or video found for a prep fetch. Titles and URLs are untrusted."""

    __tablename__ = "prep_resources"
    __table_args__ = (
        # Every search keeps its own full results (the cache reuses them per query); the
        # same URL found by two searches is shown once, when the pack is read.
        UniqueConstraint("fetch_id", "query", "url", name="uq_prep_resources_fetch_id_query_url"),
        CheckConstraint(_in("kind", PREP_KINDS), name="kind"),
        CheckConstraint(_in("section", PREP_SECTIONS), name="section"),
        Index("ix_prep_resources_provider_query_created_at", "provider", "query", "created_at"),
        Index("ix_prep_resources_provider_checked_at", "provider", "checked_at"),
    )

    fetch_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("prep_fetches.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16))
    provider: Mapped[str] = mapped_column(String(32))
    section: Mapped[str] = mapped_column(String(16))
    topic: Mapped[str] = mapped_column(Text)
    query: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    source_name: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    view_count: Mapped[int | None] = mapped_column(BigInteger)
    rank: Mapped[int] = mapped_column(Integer)
    # When the source last confirmed this item (a reused search keeps the original time).
    # YouTube data may be kept 30 days unless refreshed (ADR-0011): the re-check renews it.
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PrepInvite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """The candidate's link to the job's prep pack: one per application.

    Like sign-in sessions, only the token's SHA-256 is stored, so a database leak doesn't
    leak working links; the recruiter sees the link once, when it is made. "New link"
    replaces it (the old one stops working); links expire and can be revoked.
    """

    __tablename__ = "prep_invites"
    __table_args__ = (
        UniqueConstraint("job_candidate_id", name="uq_prep_invites_job_candidate_id"),
        UniqueConstraint("token_hash", name="uq_prep_invites_token_hash"),
    )

    job_candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PrepVisit(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One page load of the candidate portal. The id comes from the page, so a report
    sent twice (beacon retries) lands on the same visit."""

    __tablename__ = "prep_visits"
    __table_args__ = (
        Index("ix_prep_visits_job_candidate_id_started_at", "job_candidate_id", "started_at"),
    )

    job_candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="CASCADE")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Never more than the visit's wall-clock length (+1 min): a page can't inflate it.
    active_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    device: Mapped[str | None] = mapped_column(String(16))  # phone | tablet | desktop
    user_agent: Mapped[str | None] = mapped_column(Text)  # first 300 characters


class PrepEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One thing a candidate did on the portal. Item title/url/kind are copied from the
    server's prep_resources row (never from the page), so a refreshed pack or a forged
    report can't rename what was watched."""

    __tablename__ = "prep_events"
    __table_args__ = (
        CheckConstraint(_in("type", PREP_EVENT_TYPES), name="type"),
        Index("ix_prep_events_job_candidate_id_at", "job_candidate_id", "at"),
        Index("ix_prep_events_visit_id_at", "visit_id", "at"),
    )

    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("prep_visits.id", ondelete="CASCADE"))
    job_candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="CASCADE")
    )
    type: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # page time, clamped
    section: Mapped[str | None] = mapped_column(String(16))
    topic: Mapped[str | None] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)  # what was clicked, first 120 characters
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("prep_resources.id", ondelete="SET NULL")
    )
    item_kind: Mapped[str | None] = mapped_column(String(16))
    item_title: Mapped[str | None] = mapped_column(Text)
    item_url: Mapped[str | None] = mapped_column(Text)
    seconds: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int | None] = mapped_column(Integer)  # video: furthest second reached
    percent: Mapped[int | None] = mapped_column(Integer)  # video: furthest point, 0-100


class PrepHiddenItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A video or article the recruiter removed from a job's pack, by URL: it stays hidden
    from every candidate on the job, also after a refresh finds it again."""

    __tablename__ = "prep_hidden_items"
    __table_args__ = (UniqueConstraint("job_id", "url", name="uq_prep_hidden_items_job_id_url"),)

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    hidden_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PrepBlockedItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A video or article blocked for good: never shown in any job's pack, for any account,
    also when a later gathering finds it again. Admins and recruiters can lift it."""

    __tablename__ = "prep_blocked_items"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "url",
            name="uq_prep_blocked_items_organization_id_url",
            postgresql_nulls_not_distinct=True,
        ),
    )

    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    blocked_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # The job it was blocked from (for context in the list), kept if the job goes.
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"))
    # The institute whose packs it is blocked from; NULL: blocked for everyone (platform).
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )


class PrepReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A candidate flagged a video or article (once per candidate and item; the latest
    reason wins). Shown to the recruiter, who can hide it for everyone."""

    __tablename__ = "prep_reports"
    __table_args__ = (
        UniqueConstraint("job_candidate_id", "url", name="uq_prep_reports_job_candidate_id_url"),
        CheckConstraint(_in("reason", PREP_REPORT_REASONS), name="reason"),
        Index("ix_prep_reports_job_id_created_at", "job_id", "created_at"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    job_candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="CASCADE")
    )
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(16))


# ---------------------------------------------------------------- job openings
# (docs/adr/0012). Openings are public data gathered from careers sites and shared by
# every account; what an account picks (its board of shared openings) is per owner.

OPENING_SYNC_STATUSES = ("running", "done", "failed")
# skipped: not read on purpose (no API key, over the monthly credit limit); not a failure.
OPENING_FETCH_STATUSES = ("ok", "failed", "skipped")
OPENING_SYNC_TRIGGERS = ("cli", "api", "auto")


# Why an opening was closed: gone from a complete read of the company's site, or closed
# by the team (added by hand). Past its closing date is worked out when read, not stored.
OPENING_CLOSED_REASONS = ("gone_from_site", "closed_by_team")


class Opening(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One job opening on a company's careers site, as last seen there."""

    __tablename__ = "openings"
    __table_args__ = (
        UniqueConstraint("company_key", "external_id", name="uq_openings_company_key_external_id"),
        Index("ix_openings_posted_at", "posted_at"),
        Index("ix_openings_company_key_last_seen_at", "company_key", "last_seen_at"),
        Index("ix_openings_cities", "cities", postgresql_using="gin"),
        CheckConstraint("(closed_at IS NULL) = (closed_reason IS NULL)", name="closed_has_reason"),
        CheckConstraint(_in("closed_reason", OPENING_CLOSED_REASONS), name="closed_reason"),
    )

    # opening_companies.key; "manual:<company>" for one added by hand
    company_key: Mapped[str] = mapped_column(String(64))
    company: Mapped[str] = mapped_column(Text)
    sector: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    # Shown and filtered (app/openings/normalize.py): "Bengaluru, Pune", "Remote", ...
    location: Mapped[str] = mapped_column(Text, default="")
    cities: Mapped[list[str]] = mapped_column(ARRAY(String(64)), default=list, server_default="{}")
    # The site's own words, kept so location / cities can be re-derived.
    location_raw: Mapped[str] = mapped_column(Text, default="", server_default="")
    department: Mapped[str | None] = mapped_column(Text)
    employment_type: Mapped[str | None] = mapped_column(Text)  # normalize.JOB_TYPES or NULL
    url: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Last moment to apply, where the site gives one (Workday, Oracle, SuccessFactors).
    closes_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Plain text. NULL until fetched for sources whose list leaves it out (detail_ref).
    description: Mapped[str | None] = mapped_column(Text)
    # The opening's own page has more than the list: read once (raw_detail set then).
    detail_ref: Mapped[str | None] = mapped_column(Text)
    # Everything the source returned, kept for fields not used yet: the list entry
    # (replaced on every read) and the opening's own page (read once).
    # none_as_null: Python None is SQL NULL ("not read yet"), never a JSON null value.
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    raw_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    description_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    description_fetch_ms: Mapped[int | None] = mapped_column(Integer)
    role_family: Mapped[str] = mapped_column(String(64), index=True)
    tracks: Mapped[list[str]] = mapped_column(ARRAY(String(32)), default=list)
    seniority: Mapped[str] = mapped_column(String(32))
    mentions_mba: Mapped[bool | None] = mapped_column(Boolean)
    # Named skills it asks for, with weights (app/openings/skills.py): derived like the
    # role family. NULL until derived.
    skills: Mapped[dict[str, int] | None] = mapped_column(JSONB(none_as_null=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Closed for good (a passed closes_at closes it too, without a write): when and why.
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_reason: Mapped[str | None] = mapped_column(String(24))  # OPENING_CLOSED_REASONS
    # Added by hand (source "manual"): who added it. Only they or an admin change it.
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # Global search (source "jsearch"): the job board it was posted on ("LinkedIn", ...)
    # and the feed (opening_companies.key) that found it. company_key is then the employer
    # ("jsearch:<slug>"), so the company filter shows real employers. NULL otherwise.
    publisher: Mapped[str | None] = mapped_column(Text)
    feed_key: Mapped[str | None] = mapped_column(String(64), index=True)


class OpeningSync(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One gathering run over every enabled company."""

    __tablename__ = "opening_syncs"
    __table_args__ = (
        CheckConstraint(_in("status", OPENING_SYNC_STATUSES), name="status"),
        CheckConstraint(_in("trigger", OPENING_SYNC_TRIGGERS), name="trigger"),
    )

    status: Mapped[str] = mapped_column(String(16), default="running", index=True)
    trigger: Mapped[str] = mapped_column(String(16))
    # Set when only this company was checked ("Check now"); NULL = every enabled company.
    company_key: Mapped[str | None] = mapped_column(String(64))
    started_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    max_age_days: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    companies: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    companies_failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    seen: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    added: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    closed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    requests: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)


class OpeningCompany(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A company whose careers site is read for openings. Shared by every account; only
    admins change it. Seeded from app/openings/companies.toml the first time."""

    __tablename__ = "opening_companies"

    key: Mapped[str] = mapped_column(String(64), unique=True)  # never changes
    name: Mapped[str] = mapped_column(Text)
    sector: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(32))
    # What the source needs: board / tenant, pod, site / host, keywords; limits.
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    careers_url: Mapped[str | None] = mapped_column(Text)  # shown link; derived when empty
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class OpeningFetch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One company's part of a sync: how long it took, how many requests, what came back."""

    __tablename__ = "opening_fetches"
    __table_args__ = (CheckConstraint(_in("status", OPENING_FETCH_STATUSES), name="status"),)

    sync_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("opening_syncs.id", ondelete="CASCADE"), index=True
    )
    company_key: Mapped[str] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    found: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    added: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    closed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    complete: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    requests: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer)
    notes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)


class JSearchCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One real call to JSearch (docs/adr/0017): the credit ledger and the cache.

    Credits used this month = SUM(credits) since the 1st (UTC). A page asked for again
    within `jsearch_cache_hours` is read from `response` (same cache_key) instead of
    being called, and gets no row."""

    __tablename__ = "jsearch_calls"
    __table_args__ = (Index("ix_jsearch_calls_cache_key_created_at", "cache_key", "created_at"),)

    feed_key: Mapped[str] = mapped_column(String(64))
    sync_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opening_syncs.id", ondelete="SET NULL")
    )
    trigger: Mapped[str] = mapped_column(String(16))  # sync | test
    query: Mapped[str] = mapped_column(Text)
    page: Mapped[int] = mapped_column(Integer)  # 1 = first page of the query
    cache_key: Mapped[str] = mapped_column(String(40))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)  # never the key
    status: Mapped[str] = mapped_column(String(32))  # ok | http_401 | timeout | ...
    credits: Mapped[int] = mapped_column(Integer)  # charged (x-rapidapi-billing), else 1
    jobs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duration_ms: Mapped[int] = mapped_column(Integer)
    # ok: the answer as it came, served again from here while it's fresh (the cache
    # reads only ok rows). Otherwise {"error": what the API or the network said}.
    response: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))


class OpeningBoard(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An account's board of shared openings, opened by candidates through its link."""

    __tablename__ = "opening_boards"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    token: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(Text)


class OpeningShare(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An opening the account put on its board."""

    __tablename__ = "opening_shares"
    __table_args__ = (
        UniqueConstraint("board_id", "opening_id", name="uq_opening_shares_board_id_opening_id"),
    )

    board_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("opening_boards.id", ondelete="CASCADE"), index=True
    )
    opening_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("openings.id", ondelete="CASCADE"), index=True
    )
    shared_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ---------------------------------------------------------------- plans and limits
# docs/adr/0018 and docs/plan-plans-limits-admin-console.md. A plan is data (entitlements
# JSON, versioned); a subscription puts one plan version on an institute or a student;
# every counted action is a row in usage_events (held -> charged | refunded), so any
# "limit reached" can be traced to the rows that made it.

PLAN_AUDIENCES = ("student", "institute")
SUBSCRIPTION_STATUSES = ("trial", "active", "suspended", "ended")
USAGE_STATES = ("held", "charged", "refunded")
# job_added: a student's own job (JD read + match + prep + practice). recheck: the same
# job checked again with another resume. open_search: a student's own job-board search.
# match_check: a score on an institute job (the institute's pool). publish: an opening
# an institute published.
METERS = ("job_added", "recheck", "open_search", "match_check", "publish")
CONTROL_KEYS = (
    "pause_signups",
    "pause_trials",
    "pause_scoring",
    "pause_open_search",
    "pause_prep",
)


class Plan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One version of a plan. A client keeps its version until moved (grandfathering)."""

    __tablename__ = "plans"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_plans_code_version"),
        CheckConstraint(_in("audience", PLAN_AUDIENCES), name="audience"),
    )

    code: Mapped[str] = mapped_column(String(48))  # e.g. student_standard
    version: Mapped[int] = mapped_column(Integer, default=1)
    audience: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(Text)  # shown: "Standard"
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    trial_days: Mapped[int | None] = mapped_column(Integer)
    # Per month, before GST, in paise. Institutes: per joined student, by size band
    # ({"100": 27900, "500": 24900, "1000": 22900}); students: {"1": 29900}.
    prices: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # {"features": {name: bool}, "limits": {name: int}} (app/billing/catalog.py).
    entitlements: Mapped[dict[str, Any]] = mapped_column(JSONB)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class Subscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A plan on an institute or on a student (exactly one). One current row per holder;
    older rows stay as history."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint(_in("status", SUBSCRIPTION_STATUSES), name="status"),
        CheckConstraint("(organization_id IS NULL) <> (user_id IS NULL)", name="one_holder"),
        Index(
            "uq_subscriptions_current_organization_id",
            "organization_id",
            unique=True,
            postgresql_where=text("is_current AND organization_id IS NOT NULL"),
        ),
        Index(
            "uq_subscriptions_current_user_id",
            "user_id",
            unique=True,
            postgresql_where=text("is_current AND user_id IS NOT NULL"),
        ),
    )

    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    plan: Mapped["Plan"] = relationship(lazy="joined", innerjoin=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The usage period: limits count events created in [period_start, period_end).
    # A trial's period is the whole trial.
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    seats_contracted: Mapped[int | None] = mapped_column(Integer)  # institutes
    # The institute admin's cap on one student's checks a month (None: no cap).
    per_student_cap: Mapped[int | None] = mapped_column(Integer)
    # {"limits": {name: {"value": int, "until": iso|None}}, "features": {...}}.
    overrides: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    status_reason: Mapped[str | None] = mapped_column(Text)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The period start the 80% warning was sent for (sent once per period).
    warned_period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UsageEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One counted action. Held when queued, charged when it worked, refunded when it
    failed. `ref` makes it idempotent: the same action again finds this row."""

    __tablename__ = "usage_events"
    __table_args__ = (
        UniqueConstraint(
            "subscription_id", "meter", "ref", name="uq_usage_events_subscription_id_meter_ref"
        ),
        CheckConstraint(_in("meter", METERS), name="meter"),
        CheckConstraint(_in("state", USAGE_STATES), name="state"),
        Index(
            "ix_usage_events_subscription_id_meter_created_at",
            "subscription_id",
            "meter",
            "created_at",
        ),
    )

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )  # who did it
    meter: Mapped[str] = mapped_column(String(32))
    ref: Mapped[str] = mapped_column(String(200))  # e.g. "job:<id>:doc:<id>"
    subject: Mapped[str | None] = mapped_column(String(200))  # e.g. the job, for rechecks
    qty: Mapped[int] = mapped_column(Integer, default=1)
    state: Mapped[str] = mapped_column(String(16), default="held")
    job_candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="SET NULL"), index=True
    )
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)  # why refunded, etc.


class Grant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Extra allowance for one meter in the current period (a one-off grant, a referral)."""

    __tablename__ = "grants"
    __table_args__ = (CheckConstraint(_in("meter", METERS), name="meter"),)

    subscription_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE"), index=True
    )
    meter: Mapped[str] = mapped_column(String(32))
    qty: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class TrialOffer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A student trial promised from the ops tab to an email that has no account yet. It
    starts when that email signs up and confirms it, instead of the usual 7-day trial."""

    __tablename__ = "trial_offers"
    __table_args__ = (
        # One open offer per email; used or cancelled ones stay as history.
        Index(
            "uq_trial_offers_open_email",
            "email",
            unique=True,
            postgresql_where=text("used_at IS NULL AND cancelled_at IS NULL"),
        ),
        CheckConstraint("days BETWEEN 1 AND 90", name="days"),
    )

    email: Mapped[str] = mapped_column(String(320))  # lower-case
    days: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # unused by then: void
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminAction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Every change made from the admin console or an institute's settings: who, what,
    before and after, and why. The History tab and the audit trail."""

    __tablename__ = "admin_actions"
    __table_args__ = (Index("ix_admin_actions_created_at", "created_at"),)

    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(48))  # e.g. subscription.extend_trial
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    subject_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    reason: Mapped[str | None] = mapped_column(Text)


class PlatformControl(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A platform-wide switch (CONTROL_KEYS), set from the admin console."""

    __tablename__ = "platform_controls"
    __table_args__ = (
        UniqueConstraint("key", name="uq_platform_controls_key"),
        CheckConstraint(_in("key", CONTROL_KEYS), name="key"),
    )

    key: Mapped[str] = mapped_column(String(32))
    on: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class EmailCode(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A one-time code sent by email (sign-up verification). Only its hash is stored."""

    __tablename__ = "email_codes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(16))  # verify
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class OutboundEmail(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Every email the app sent or tried to send (debugging: "I never got the code")."""

    __tablename__ = "outbound_emails"
    __table_args__ = (Index("ix_outbound_emails_created_at", "created_at"),)

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    to_email: Mapped[str] = mapped_column(String(320))
    template: Mapped[str] = mapped_column(String(32))  # verify_code | usage_warning | ...
    subject: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)  # never a code in plain text (masked)
    backend: Mapped[str] = mapped_column(String(16))  # console | smtp
    status: Mapped[str] = mapped_column(String(16))  # sent | logged | failed
    error: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- the student's own flow


class FollowedCompany(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A company a student follows (their openings feed)."""

    __tablename__ = "followed_companies"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "company_key", name="uq_followed_companies_user_id_company_key"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    company_key: Mapped[str] = mapped_column(String(64))


class StudentSearch(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A student's own Open Search: what they asked, whether it cost a credit, what came
    back. The query is private to the student."""

    __tablename__ = "student_searches"
    __table_args__ = (Index("ix_student_searches_user_id_created_at", "user_id", "created_at"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    query: Mapped[str] = mapped_column(Text)  # cleaned (lower case, single spaces)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    credits: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32))  # ok | refused | error code
    opening_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(36)), default=list, server_default="{}"
    )
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


__all__ = [
    "AdminAction",
    "ApiCall",
    "Base",
    "Candidate",
    "CandidateResume",
    "CompanyProfile",
    "CriterionEvaluation",
    "Document",
    "EmailCode",
    "FollowedCompany",
    "Grant",
    "Job",
    "JobCandidate",
    "LLMCall",
    "ModelPrice",
    "Opening",
    "OpeningBoard",
    "OpeningCompany",
    "OpeningFetch",
    "OpeningShare",
    "OpeningSync",
    "Organization",
    "OutboundEmail",
    "Plan",
    "PlatformControl",
    "PrepBlockedItem",
    "PrepEvent",
    "PrepFetch",
    "PrepHiddenItem",
    "PrepInvite",
    "PrepReport",
    "PrepResource",
    "PrepVisit",
    "ResumeFixSet",
    "Rubric",
    "ScoringRun",
    "SearchEvent",
    "StudentSearch",
    "Subscription",
    "UsageEvent",
    "User",
    "UserSession",
]


class PracticeSet(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Likely interview questions for one rubric (docs/adr/0016): one LLM call per JD,
    shared by every candidate. queued -> generating -> ready | failed."""

    __tablename__ = "practice_sets"
    __table_args__ = (
        UniqueConstraint("rubric_id", "prompt_version", name="uq_practice_sets_rubric_prompt"),
        CheckConstraint(_in("status", PRACTICE_SET_STATUSES), name="status"),
    )

    rubric_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rubrics.id", ondelete="CASCADE"), index=True
    )
    prompt_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    # [{key, criterion_key, question, good_answer: [..]}]: criterion questions only; the two
    # general questions are added when read.
    questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    model: Mapped[str | None] = mapped_column(Text)
    llm_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("llm_calls.id", ondelete="SET NULL")
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)  # claim to finish, incl. failures
    dropped: Mapped[int | None] = mapped_column(Integer)  # LLM questions rejected by the checks
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)


class ResumeFixSet(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Resume fixes for one scoring run (one resume against one job, docs/adr/0019): one
    LLM call, made only when the student asks. queued -> generating -> ready | failed."""

    __tablename__ = "resume_fix_sets"
    __table_args__ = (
        UniqueConstraint("run_id", "prompt_version", name="uq_resume_fix_sets_run_prompt"),
        CheckConstraint(_in("status", PRACTICE_SET_STATUSES), name="status"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scoring_runs.id", ondelete="CASCADE"), index=True
    )
    # Who asked and for which application (cost per client, debugging).
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    job_candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="SET NULL")
    )
    prompt_version: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    # [{key, suggestion, place, only_if}] in the order asked (key requirements first).
    fixes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    model: Mapped[str | None] = mapped_column(Text)
    llm_call_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("llm_calls.id", ondelete="SET NULL")
    )
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queued_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    dropped: Mapped[int | None] = mapped_column(Integer)  # LLM fixes rejected by the checks
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)


class PracticeAnswer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A candidate's practice on one question: a tick and private notes (team: counts only)."""

    __tablename__ = "practice_answers"
    __table_args__ = (
        UniqueConstraint(
            "job_candidate_id", "question_key", name="uq_practice_answers_application_key"
        ),
    )

    job_candidate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_candidates.id", ondelete="CASCADE"), index=True
    )
    question_key: Mapped[str] = mapped_column(String(128))
    practised: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    notes: Mapped[str | None] = mapped_column(Text)
