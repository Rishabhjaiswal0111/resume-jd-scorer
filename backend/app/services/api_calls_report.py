"""Where outside calls go, and who and what caused them (`make api-calls`, ADR-0011).

Read back from `api_calls` (every request to YouTube, Google News, Wikimedia, careers
sites, OpenRouter) and `llm_calls` (every model attempt). Each row carries the trigger
(why), the user (whom), the job and the prep gathering, so any call can be traced:

    make api-calls                      last 7 days, everything
    make api-calls service=youtube      one service
    make api-calls user=alice@...       one user's calls
    make api-calls job=<job id>         one job's calls
    make api-calls trigger=recheck      one reason
"""

# The f-strings below only splice fixed SQL fragments from this module; every outside
# value (days, service, user, job, trigger) is a bound parameter.
# ruff: noqa: S608

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.services.timing_report import Section, format_sections


@dataclass(frozen=True)
class Filters:
    days: int = 7
    service: str | None = None
    user: str | None = None  # email
    job: UUID | None = None
    trigger: str | None = None
    latest: int = 25


def _where(f: Filters, alias: str, *, llm: bool = False) -> str:
    parts = [f"{alias}.created_at >= now() - make_interval(days => :days)"]
    if f.service and not llm:
        parts.append(f"{alias}.service = :service")
    if f.user:
        parts.append(f"{alias}.user_id = (SELECT id FROM users WHERE email = :user)")
    if f.job:
        parts.append(f"{alias}.job_id = :job")
    if f.trigger:
        parts.append(f"{alias}.trigger = :trigger")
    return " AND ".join(parts)


async def _rows(session: AsyncSession, sql: str, f: Filters) -> list[tuple[Any, ...]]:
    params = {
        "days": f.days,
        "service": f.service,
        "user": f.user,
        "job": f.job,
        "trigger": f.trigger,
        "latest": f.latest,
    }
    result = await session.execute(text(sql), params)
    return [tuple(r) for r in result.all()]


_WHO = "coalesce(u.email, '(system)')"
# llm_calls rows written before migration 0017 have no trigger and no user.
_LLM_WHO = (
    "coalesce(u.email, CASE WHEN a.trigger IS NULL THEN '(not recorded)' ELSE '(system)' END)"
)
_FAILED = "count(*) FILTER (WHERE a.outcome <> 'ok')"


async def build(session: AsyncSession, settings: Settings, f: Filters) -> list[Section]:
    s: list[Section] = []
    w = _where(f, "a")
    s.append(
        Section(
            "Outside services",
            "every request; failed = any answer but OK (quota, 404, timeout, ...); units = "
            "YouTube quota",
            ["service", "operation", "calls", "failed", "units", "p50 ms", "last call (UTC)"],
            await _rows(
                session,
                f"""SELECT a.service, a.operation, count(*), {_FAILED}, sum(a.units),
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY a.duration_ms),
                       to_char(max(a.created_at) AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI')
                    FROM api_calls a WHERE {w}
                    GROUP BY 1, 2 ORDER BY 3 DESC""",
                f,
            ),
        )
    )
    s.append(
        Section(
            "Who and why",
            "trigger = why the call was made; (system) = no user (re-check, scheduled sync)",
            ["trigger", "user", "service", "operation", "calls", "failed", "units"],
            await _rows(
                session,
                f"""SELECT a.trigger, {_WHO}, a.service, a.operation, count(*), {_FAILED},
                       sum(a.units)
                    FROM api_calls a LEFT JOIN users u ON u.id = a.user_id WHERE {w}
                    GROUP BY 1, 2, 3, 4 ORDER BY 5 DESC""",
                f,
            ),
        )
    )
    s.append(
        Section(
            "By job",
            "outside requests and model calls per job (top 20 by requests)",
            ["job", "owner", "requests", "youtube units", "model calls", "model $"],
            await _rows(
                session,
                f"""WITH a AS (
                      SELECT a.job_id, count(*) AS n, sum(a.units) AS units
                      FROM api_calls a WHERE {w} AND a.job_id IS NOT NULL GROUP BY 1),
                    l AS (
                      SELECT a.job_id, count(*) AS n, sum(a.cost_usd) AS cost
                      FROM llm_calls a WHERE {_where(f, "a", llm=True)} AND a.job_id IS NOT NULL
                      GROUP BY 1)
                    SELECT left(j.title, 40), u.email, coalesce(a.n, 0), a.units,
                           coalesce(l.n, 0), l.cost
                    FROM jobs j JOIN users u ON u.id = j.owner_id
                    LEFT JOIN a ON a.job_id = j.id LEFT JOIN l ON l.job_id = j.id
                    WHERE a.job_id IS NOT NULL OR l.job_id IS NOT NULL
                    ORDER BY 3 DESC, 5 DESC LIMIT 20""",
                f,
            ),
        )
    )
    s.append(
        Section(
            "YouTube quota today",
            "YouTube's day runs midnight to midnight Pacific. search.list has its own bucket "
            f"(the app stops at YOUTUBE_DAILY_SEARCHES = {settings.youtube_daily_searches}); "
            "videos.list uses 'Queries per day'. Refused calls are counted: they cost too.",
            ["operation", "calls", "refused", "units"],
            await _rows(
                session,
                """SELECT a.operation, count(*), count(*) FILTER (WHERE a.outcome <> 'ok'),
                       sum(a.units)
                   FROM api_calls a
                   WHERE a.service = 'youtube'
                     AND a.created_at >= (date_trunc('day', now() AT TIME ZONE
                         'America/Los_Angeles') AT TIME ZONE 'America/Los_Angeles')
                   GROUP BY 1 ORDER BY 1""",
                f,
            ),
        )
    )
    if not f.service:
        s.append(
            Section(
                "Model calls",
                "llm_calls (attempts, including cache hits at $0); rows before migration "
                "0017 have no trigger",
                ["purpose", "trigger", "user", "calls", "failed", "cache hits", "$"],
                await _rows(
                    session,
                    f"""SELECT a.purpose, coalesce(a.trigger, '-'), {_LLM_WHO}, count(*),
                           count(*) FILTER (WHERE a.status <> 'success'),
                           count(*) FILTER (WHERE a.cache_hit), sum(a.cost_usd)
                        FROM llm_calls a LEFT JOIN users u ON u.id = a.user_id
                        WHERE {_where(f, "a", llm=True)}
                        GROUP BY 1, 2, 3 ORDER BY 4 DESC""",
                    f,
                ),
            )
        )
    s.append(
        Section(
            "Not attributed",
            "calls made with no context (trigger 'unknown'): a code path to fix; none expected",
            ["table", "service / purpose", "origin", "calls"],
            await _rows(
                session,
                f"""SELECT 'api_calls', a.service, coalesce(a.origin, '-'), count(*)
                    FROM api_calls a WHERE {w} AND a.trigger = 'unknown' GROUP BY 1, 2, 3
                    UNION ALL
                    SELECT 'llm_calls', a.purpose, '-', count(*)
                    FROM llm_calls a WHERE {_where(f, "a", llm=True)}
                      AND a.trigger = 'unknown' GROUP BY 1, 2, 3""",
                f,
            ),
        )
    )
    s.append(
        Section(
            f"Latest {f.latest} requests",
            "newest first; what = the search text or how many videos were looked up",
            ["at (UTC)", "service", "operation", "outcome", "ms", "trigger", "user", "job", "what"],
            await _rows(
                session,
                f"""SELECT to_char(a.created_at AT TIME ZONE 'UTC', 'MM-DD HH24:MI:SS'),
                       a.service, a.operation, a.outcome, a.duration_ms, a.trigger, {_WHO},
                       coalesce(left(j.title, 28), '-'),
                       coalesce(left(a.detail->>'q', 40), (a.detail->>'ids') || ' ids', '-')
                    FROM api_calls a LEFT JOIN users u ON u.id = a.user_id
                    LEFT JOIN jobs j ON j.id = a.job_id
                    WHERE {w} ORDER BY a.created_at DESC LIMIT :latest""",
                f,
            ),
        )
    )
    return s


def render(sections: list[Section], f: Filters) -> str:
    scope = [
        f"{k}={v}"
        for k, v in (
            ("service", f.service),
            ("user", f.user),
            ("job", f.job),
            ("trigger", f.trigger),
        )
        if v
    ]
    head = f"Outside calls, last {f.days} days" + (f" ({', '.join(scope)})" if scope else "")
    return "\n".join([head, *format_sections(sections)])
