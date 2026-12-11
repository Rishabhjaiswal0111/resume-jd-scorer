"""Typed application settings.

All configuration comes from environment variables (or the repo-root `.env`).
The app fails fast at startup if a required value is missing or invalid.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnv = Literal["dev", "test", "staging", "prod"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Works whether the process starts in backend/ or the repo root.
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- app ---
    app_env: AppEnv = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = False
    # NoDecode: read the raw string so the validator below can split CSV.
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )

    # --- database ---
    database_url: str = (
        "postgresql+asyncpg://jdscorer:jdscorer_dev_password@localhost:5432/jdscorer"
    )
    db_pool_size: int = 5
    db_connect_timeout_seconds: float = 5.0

    # --- storage ---
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_root: Path = Path("./var/storage")

    # --- uploads (PLAN.md §11.8) ---
    max_upload_bytes: int = 10 * 1024 * 1024
    max_pdf_pages: int = 20

    # --- LLM ---
    # "<provider>/<model as the provider names it>": anthropic/claude-haiku-5-5 or
    # openrouter/deepseek/deepseek-v4.1-flash
    llm_default_model: str = "anthropic/claude-haiku-5-5"
    llm_timeout_seconds: float = 90.0
    llm_max_retries: int = 3  # retries for timeouts / 429 / 5xx (attempts = retries + 1)
    llm_retry_base_seconds: float = 1.0
    llm_temperature: float = 0.0  # OpenRouter only; Claude models reject sampling params
    llm_seed: int = 7  # OpenRouter only
    llm_max_output_tokens: int = 16000  # Claude: includes thinking tokens
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"  # Claude only
    llm_cache_enabled: bool = True
    # OpenRouter provider routing: never send resumes to providers that keep prompts.
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_data_collection: Literal["allow", "deny"] = "deny"
    # manual/<name>: prompts are written here and answers are read back (no API, $0).
    manual_llm_dir: Path = Path("./var/manual_llm")
    # How long one request waits for the answer file before returning LLM_RESPONSE_PENDING.
    # The UI retries pending requests itself, so a short wait just avoids a failed run row
    # every few seconds while the answer is being written.
    manual_llm_wait_seconds: float = 20.0

    # Background workers (docs/plan-jobs-and-search.md) wait this long for a manual answer:
    # one long wait instead of a failed run row every manual_llm_wait_seconds.
    manual_llm_background_wait_seconds: float = 900.0

    # --- accounts ---
    session_cookie_name: str = "jds_session"
    session_days: int = 14
    # Demo account created by `make demo` (and shown on the sign-in page in non-prod).
    demo_email: str = "demo@jdscorer.app"
    demo_password: SecretStr = SecretStr("demo1234")

    # --- background scoring (Postgres-backed queue) ---
    workers_enabled: bool = True
    worker_concurrency: int = 3
    worker_poll_seconds: float = 3.0
    # A claim older than this is assumed dead (crash / restart) and handed out again. Must
    # exceed the longest single job (manual wait + scoring).
    worker_stale_claim_seconds: float = 1200.0

    # --- interview practice questions (docs/adr/0016): one LLM call per job description ---
    practice_enabled: bool = True

    # --- interview prep packs (docs/adr/0008) ---
    prep_enabled: bool = True
    # YouTube Data API v3 key (Google Cloud). Unset: packs have news only, no videos.
    youtube_api_key: SecretStr | None = None
    prep_http_timeout_seconds: float = 10.0
    # A recruiter can ask for fresh results at most this often per job.
    prep_refresh_min_hours: float = 6.0
    # A search already answered is reused instead of asking the source again (YouTube
    # allows ~100 searches a day). None = kept for good: only the recruiter's Refresh, or a
    # changed JD (different searches), asks again. Stored videos are still re-checked
    # within 30 days (below), which costs no search.
    # YouTube allows ~100 searches a day (search.list's own bucket); stop before that so no
    # refused call is paid for. Region (ISO code, e.g. "IN"): drop videos blocked there.
    youtube_daily_searches: int = 100
    prep_region: str | None = None
    prep_video_cache_hours: float | None = None
    prep_news_cache_hours: float | None = None
    # YouTube data may be kept 30 days unless refreshed (ADR-0011): stored videos still in
    # use are re-checked (videos.list, 1 unit per 50, no search) from this age; a refused
    # re-check is retried after `prep_recheck_retry_hours`. The worker looks for due work
    # every `prep_recheck_poll_minutes`.
    prep_video_recheck_days: float = 25
    prep_recheck_retry_hours: float = 6
    prep_recheck_poll_minutes: float = 60
    # api_calls rows (who called which outside service) are kept this long (None: forever).
    api_calls_keep_days: int | None = 365
    # Company profiles (Wikidata / Wikipedia). Contact info (a URL or an email) in the
    # User-Agent raises Wikimedia's limit from 10 to 200 requests a minute.
    wikimedia_contact: str | None = None
    prep_company_cache_days: float = 30.0
    prep_company_not_found_days: float = 7.0
    # A candidate's prep link (the portal) stops working after this many days.
    prep_invite_days: int = 30

    # --- job openings from careers sites (docs/adr/0012) ---
    openings_enabled: bool = True
    # Edit these files to change the companies / role rules (defaults: app/openings/*.toml).
    openings_companies_file: Path | None = None
    openings_roles_file: Path | None = None
    openings_max_age_days: int = Field(default=7, ge=1, le=60)  # only openings this recent
    openings_max_per_company: int = Field(default=100, ge=1, le=1000)
    openings_concurrency: int = Field(default=6, ge=1, le=32)  # companies gathered at once
    # Workday rate-limits across its tenants (HTTP 429), so fewer of those at once.
    openings_workday_concurrency: int = Field(default=2, ge=1, le=8)
    openings_request_gap_seconds: float = 0.4  # between one company's requests
    # Read the full description of new openings whose list leaves it out (Workday, Oracle,
    # SmartRecruiters), up to this many per company per sync; the rest load when opened.
    openings_fetch_descriptions: bool = True
    openings_descriptions_per_company: int = Field(default=150, ge=0, le=1000)
    openings_timeout_seconds: float = 30.0
    openings_min_sync_minutes: float = 10.0  # "Sync latest data" no more often than this
    openings_sync_stale_minutes: float = 30.0  # a sync still "running" after this crashed
    # The worker starts a full careers-site sync when the last one is this old (0 = off),
    # and looks for due syncs (this and each Global search feed's own) this often.
    openings_schedule_enabled: bool = True  # off: syncs only when asked (tests)
    openings_auto_sync_hours: float = Field(default=12.0, ge=0)
    openings_schedule_poll_minutes: float = Field(default=5.0, gt=0)

    # --- Global search: job-board openings through JSearch (docs/adr/0017) ---
    # Never logged or recorded; sent only as the x-api-key header. No key = no calls.
    jsearch_api_key: SecretStr | None = None
    jsearch_base_url: str = "https://api.openwebninja.com/jsearch"
    # Hard limit: a call that would pass it is never made (1 credit = 1 page of 10 jobs).
    jsearch_monthly_credits: int = Field(default=200, ge=0)
    # A page asked for again within this time is served from the stored answer, no call.
    jsearch_cache_hours: float = Field(default=12.0, ge=0)

    # --- plans, limits and email (docs/adr/0018) ---
    # Students confirm their email with a code before a trial or any counted action.
    email_verification_required: bool = True
    email_code_minutes: int = Field(default=15, gt=0)
    # console: written to outbound_emails and the log only (dev); smtp: sent.
    email_backend: str = "console"
    email_from: str = "JD Scorer <no-reply@jdscorer.app>"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    # Credits a month for students' own Open Search searches, inside the JSearch plan
    # (the platform feed keeps jsearch_monthly_credits).
    student_search_monthly_credits: int = Field(default=0, ge=0)
    # The ops tab's days run midnight to midnight here (docs/adr/0020).
    ops_timezone: str = "Asia/Kolkata"
    # Abuse limits, whatever the plan (an hour, per account).
    safety_jobs_per_hour: int = Field(default=20, ge=1)
    safety_searches_per_hour: int = Field(default=5, ge=1)

    # --- scoring (PLAN.md §7) ---
    # Engine 1.1.0: off by default; knock-out criteria replace the flat -30 penalty.
    scoring_hard_fail_penalty: bool = False
    anthropic_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    deepseek_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept `CORS_ORIGINS` as CSV (`http://a,http://b`) or a JSON list.

        NoDecode disables pydantic-settings' JSON decoding, so both forms
        arrive here as raw strings.
        """
        if not isinstance(value, str):
            return value
        if value.lstrip().startswith("["):
            return json.loads(value)
        return [item.strip() for item in value.split(",") if item.strip()]

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
