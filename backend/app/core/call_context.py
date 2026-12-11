"""Who and what caused an outside call (ADR-0011).

Every call to an outside service (YouTube, Google News, Wikimedia, careers sites, the LLM)
is recorded with the context that caused it: the trigger (why), the user (whom), the job
and the prep gathering. The context travels in a ContextVar, so the HTTP layer records it
without every function passing ids down; asyncio tasks copy it, so work started from a
request keeps the request's user.

Set it where the work starts: the signed-in request (deps.current_user), each worker task,
the CLI. Narrow it with `calls_for(...)`, which keeps what it doesn't override.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

# Why a call was made. "unknown" means a code path set no context: a gap to fix.
TRIGGERS = (
    "request",  # a signed-in user's request, no narrower reason
    "jd_parse",  # reading a JD (LLM)
    "scoring",  # scoring a resume (LLM)
    "practice",  # writing a job's practice questions (LLM)
    "resume_fix",  # writing resume fixes for one match (LLM, docs/adr/0019)
    "jd_ready",  # a JD was read: its first prep pack
    "company_changed",  # the recruiter changed the company: a new pack
    "refresh",  # the recruiter's Refresh on a prep pack
    "recheck",  # the 30-day re-check of stored YouTube videos
    "openings_sync",  # reading careers sites for openings
    "opening_detail",  # reading one opening's page
    "company_test",  # an admin testing a careers-site setting
    "price_lookup",  # model prices (CLI)
    "cli",  # another CLI command
    "unknown",
)


@dataclass(frozen=True)
class CallContext:
    trigger: str = "unknown"
    user_id: UUID | None = None
    job_id: UUID | None = None
    prep_fetch_id: UUID | None = None
    origin: str | None = None  # "POST /api/v1/jobs/{job_id}/prep/refresh", "worker", "cli:..."
    extra: dict[str, str] = field(default_factory=dict)  # other ids: run, opening, sync, ...


_current: ContextVar[CallContext | None] = ContextVar("call_context", default=None)


def current() -> CallContext:
    return _current.get() or CallContext()


def set_context(context: CallContext) -> None:
    """Replace the context for the rest of this task (a request dependency)."""
    _current.set(context)


@contextmanager
def calls_for(trigger: str | None = None, **values: Any) -> Iterator[CallContext]:
    """Narrow the context for a block: fields given replace the current ones, `extra`
    entries are added. Ids may be UUIDs or None."""
    base = current()
    extra = {**base.extra, **{k: str(v) for k, v in (values.pop("extra", None) or {}).items()}}
    context = replace(base, **values, extra=extra)
    if trigger is not None:
        context = replace(context, trigger=trigger)
    token = _current.set(context)
    try:
        yield context
    finally:
        _current.reset(token)
