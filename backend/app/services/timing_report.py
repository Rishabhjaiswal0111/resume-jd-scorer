"""How long each stage takes, read back from what the pipeline stores (`make timings`).

Every number comes from stored rows, so the report answers "where does the time go?"
for any period without re-running anything:

- extraction: documents.extraction_ms
- JD parsing: rubrics.parse_ms and the jobs' queued/started/finished timestamps
- model calls: llm_calls.latency_ms (manual mode: time until the answer file appeared)
- resume scoring: scoring_runs.timings per step, job_candidates queue wait / scoring time
- search: search_events
- interview-prep packs: prep_fetches (duration, per-source timings, YouTube quota, notes),
  company_profiles (Wikidata / Wikipedia lookups: found / not_found / failed)
- interview practice: practice_sets (one question set per JD: generation time, queue wait,
  questions dropped by the checks, outcome)
- job openings: opening_syncs (whole runs), opening_fetches (per careers-site source:
  list + description time, requests, failures), openings.description_fetch_ms (read when
  someone opened an opening), jsearch_calls (Global search: each call and its credits)
"""

# The f-strings below only splice fixed column names and step keys from this module; the
# one outside value (days) is always a bound parameter.
# ruff: noqa: S608

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_STATS = """
    count({v}) AS n,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY {v}) AS p50,
    percentile_cont(0.95) WITHIN GROUP (ORDER BY {v}) AS p95,
    max({v}) AS max
"""
_MS = "EXTRACT(EPOCH FROM ({end} - {start})) * 1000"


@dataclass
class Section:
    title: str
    note: str
    columns: list[str]
    rows: list[tuple[Any, ...]]


async def _rows(session: AsyncSession, sql: str, days: int) -> list[tuple[Any, ...]]:
    result = await session.execute(text(sql), {"days": days})
    return [tuple(r) for r in result.all()]


def _since(column: str = "created_at") -> str:
    return f"{column} >= now() - make_interval(days => :days)"


async def build(session: AsyncSession, days: int) -> list[Section]:
    s: list[Section] = []
    stat = _STATS.format

    s.append(
        Section(
            "Text extraction",
            "documents.extraction_ms; one row per new file (re-uploads reuse the stored text)",
            ["kind", "extractor", "n", "p50 ms", "p95 ms", "max ms", "ms/page p50"],
            await _rows(
                session,
                f"""SELECT kind, extractor, {stat(v="extraction_ms")},
                    percentile_cont(0.5) WITHIN GROUP
                        (ORDER BY extraction_ms::float / greatest(page_count, 1))
                FROM documents WHERE extraction_ms IS NOT NULL AND {_since()}
                GROUP BY kind, extractor ORDER BY kind, extractor""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Slowest extractions",
            "candidates for OCR / size limits",
            ["kind", "file", "pages", "chars", "ms"],
            await _rows(
                session,
                f"""SELECT kind, left(original_filename, 40), page_count, char_count,
                    extraction_ms
                FROM documents WHERE extraction_ms IS NOT NULL AND {_since()}
                ORDER BY extraction_ms DESC LIMIT 5""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "JD parsing",
            "rubrics.parse_ms (model + repair + validation); jobs: queue wait and parse time",
            ["measure", "n", "p50 ms", "p95 ms", "max ms"],
            await _rows(
                session,
                f"""SELECT 'rubric parse', {stat(v="parse_ms")} FROM rubrics
                    WHERE parse_ms IS NOT NULL AND {_since()}
                UNION ALL
                SELECT 'job queue wait',
                    {stat(v=_MS.format(end="parse_started_at", start="parse_queued_at"))}
                    FROM jobs WHERE parse_started_at IS NOT NULL AND {_since()}
                UNION ALL
                SELECT 'job parse (started -> ready/failed)',
                    {stat(v=_MS.format(end="parse_finished_at", start="parse_started_at"))}
                    FROM jobs WHERE parse_finished_at IS NOT NULL AND {_since()}""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Model calls",
            "llm_calls.latency_ms per attempt; provider 'manual' = time a person took to answer",
            ["provider", "purpose", "status", "n", "p50 ms", "p95 ms", "max ms", "cache hits"],
            await _rows(
                session,
                f"""SELECT provider, purpose, status, {stat(v="latency_ms")},
                    count(*) FILTER (WHERE cache_hit)
                FROM llm_calls WHERE {_since()}
                GROUP BY provider, purpose, status ORDER BY provider, purpose, status""",
                days,
            ),
        )
    )
    steps = ["extract_resume_ms", "jd_parse_ms", "redact_ms", "evaluate_ms", "score_ms"]
    steps += ["save_ms", "total_ms"]
    step_sql = " UNION ALL ".join(
        f"""SELECT '{step}', status,
            {stat(v=f"(timings->>'{step}')::int")}
            FROM scoring_runs WHERE timings ? '{step}' AND {_since()} GROUP BY status"""
        for step in steps
    )
    s.append(
        Section(
            "Resume scoring: steps of each run",
            "scoring_runs.timings; failed runs keep the time spent up to the failure",
            ["step", "status", "n", "p50 ms", "p95 ms", "max ms"],
            await _rows(session, step_sql, days),
        )
    )
    s.append(
        Section(
            "Resume scoring: queue",
            "job_candidates: waiting for a worker, then being scored (incl. model wait)",
            ["measure", "n", "p50 ms", "p95 ms", "max ms"],
            await _rows(
                session,
                f"""SELECT 'queue wait', {stat(v=_MS.format(end="started_at", start="queued_at"))}
                    FROM job_candidates WHERE started_at IS NOT NULL AND {_since("queued_at")}
                UNION ALL
                SELECT 'scoring', {stat(v=_MS.format(end="finished_at", start="started_at"))}
                    FROM job_candidates WHERE finished_at IS NOT NULL AND {_since("queued_at")}
                UNION ALL
                SELECT 'end to end', {stat(v=_MS.format(end="finished_at", start="queued_at"))}
                    FROM job_candidates WHERE finished_at IS NOT NULL AND {_since("queued_at")}
                """,
                days,
            ),
        )
    )
    s.append(
        Section(
            "Outcomes",
            "failed runs by reason; candidates needing more than one attempt",
            ["what", "code", "count"],
            await _rows(
                session,
                f"""SELECT 'failed run', coalesce(error_code, '?'), count(*) FROM scoring_runs
                    WHERE status = 'failed' AND {_since()} GROUP BY error_code
                UNION ALL
                SELECT 'still working', status, count(*) FROM scoring_runs
                    WHERE status NOT IN ('completed', 'failed') AND {_since()} GROUP BY status
                UNION ALL
                SELECT 'candidate attempts > 1', '', count(*) FROM job_candidates
                    WHERE attempts > 1 AND {_since("queued_at")}
                ORDER BY 1, 3 DESC""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Search",
            "search_events; zero-hit searches show what recruiters look for but don't have",
            ["n", "p50 ms", "p95 ms", "max ms", "avg hits", "zero-hit %", "top match p50"],
            await _rows(
                session,
                f"""SELECT {stat(v="duration_ms")}, round(avg(hit_count), 1),
                    round(100.0 * count(*) FILTER (WHERE hit_count = 0) / nullif(count(*), 0)),
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY top_match)
                FROM search_events WHERE {_since()}""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Slowest searches",
            "query start, terms, database size",
            ["query", "terms", "resumes", "hits", "ms"],
            await _rows(
                session,
                f"""SELECT left(regexp_replace(query, '\\s+', ' ', 'g'), 50), term_count,
                    total_candidates, hit_count, duration_ms
                FROM search_events WHERE {_since()} ORDER BY duration_ms DESC LIMIT 5""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Interview-prep packs",
            "prep_fetches.timings per source; queue wait = started - queued",
            ["step", "n", "p50 ms", "p95 ms", "max ms"],
            await _rows(
                session,
                f"""SELECT 'gather (total)', {stat(v="duration_ms")}
                    FROM prep_fetches WHERE duration_ms IS NOT NULL AND {_since()}
                UNION ALL
                SELECT 'queue wait', {stat(v=_MS.format(end="started_at", start="queued_at"))}
                    FROM prep_fetches WHERE started_at IS NOT NULL AND {_since()}
                """
                + "".join(
                    f"""UNION ALL
                SELECT '{step}', {stat(v=f"(timings->>'{step}')::int")}
                    FROM prep_fetches WHERE timings ? '{step}' AND {_since()}
                """
                    for step in ("news_ms", "yt_search_ms", "yt_videos_ms", "company_ms")
                ),
                days,
            ),
        )
    )
    s.append(
        Section(
            "Interview practice",
            "practice_sets: one question set per JD; queue wait = started - queued",
            ["what", "n", "p50", "p95", "max"],
            await _rows(
                session,
                f"""SELECT 'generate ms', {stat(v="duration_ms")}
                    FROM practice_sets WHERE duration_ms IS NOT NULL AND {_since()}
                UNION ALL
                SELECT 'queue wait ms',
                    {stat(v=_MS.format(end="started_at", start="queued_at"))}
                    FROM practice_sets WHERE started_at IS NOT NULL AND {_since()}
                UNION ALL
                SELECT 'questions per set', {stat(v="jsonb_array_length(questions)")}
                    FROM practice_sets WHERE status = 'ready' AND {_since()}
                UNION ALL
                SELECT 'dropped per set', {stat(v="dropped")}
                    FROM practice_sets WHERE dropped IS NOT NULL AND {_since()}
                UNION ALL
                SELECT 'sets ' || status || coalesce(' ' || error_code, ''),
                    count(*), NULL, NULL, NULL
                    FROM practice_sets WHERE {_since()} GROUP BY status, error_code
                """,
                days,
            ),
        )
    )
    s.append(
        Section(
            "Interview-prep outcomes",
            "fetches by status; YouTube searches (own bucket, ~100/day, Pacific days) and units "
            "per day; results; why things were missing; items the content rules dropped",
            ["what", "detail", "count"],
            await _rows(
                session,
                f"""SELECT 'fetch', status || coalesce(' ' || error_code, ''), count(*)
                    FROM prep_fetches WHERE {_since()} GROUP BY status, error_code
                UNION ALL
                SELECT 'youtube units', to_char(created_at, 'YYYY-MM-DD'), sum(yt_units)
                    FROM prep_fetches WHERE yt_units > 0 AND {_since()}
                    GROUP BY to_char(created_at, 'YYYY-MM-DD')
                UNION ALL
                SELECT 'youtube searches',
                    to_char(created_at AT TIME ZONE 'America/Los_Angeles', 'YYYY-MM-DD'),
                    sum((timings->>'yt_searches')::int)
                    FROM prep_fetches WHERE timings ? 'yt_searches' AND {_since()}
                    GROUP BY 2
                UNION ALL
                SELECT 'dropped (' || (s->>'provider') || ')', d->>'reason', count(*)
                    FROM prep_fetches, jsonb_array_elements(searches) AS s,
                        jsonb_array_elements(coalesce(s->'dropped', '[]'::jsonb)) AS d
                    WHERE NOT coalesce((s->>'cached')::bool, false)
                      AND {_since("prep_fetches.created_at")}
                    GROUP BY 1, 2
                UNION ALL
                SELECT 'company profile', status || coalesce(' ' || error_code, ''), count(*)
                    FROM company_profiles WHERE {_since()} GROUP BY status, error_code
                UNION ALL
                SELECT 'empty packs', '', count(*) FROM prep_fetches
                    WHERE status = 'ready' AND result_count = 0 AND {_since()}
                UNION ALL
                SELECT 'note', note, count(*)
                    FROM prep_fetches, jsonb_array_elements_text(notes) AS note
                    WHERE {_since("prep_fetches.created_at")} GROUP BY note
                ORDER BY 1, 2""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Job-openings syncs",
            "opening_syncs: whole runs over every enabled company (careers sites are read a "
            "few at a time, politely)",
            ["status", "trigger", "n", "p50 s", "p95 s", "max s", "openings p50", "requests p50"],
            await _rows(
                session,
                f"""SELECT status, trigger, {stat(v="duration_ms / 1000.0")},
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY seen),
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY requests)
                FROM opening_syncs WHERE {_since("started_at")}
                GROUP BY status, trigger ORDER BY status, trigger""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Job-openings sources",
            "opening_fetches per source type: one company's list (+ new descriptions, "
            "details_ms) per row; failed = the site refused or broke",
            [
                "source",
                "n",
                "p50 ms",
                "p95 ms",
                "max ms",
                "req p50",
                "found p50",
                "details ms p50",
                "failed",
            ],
            await _rows(
                session,
                f"""SELECT source, {stat(v="duration_ms")},
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY requests),
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY found),
                    percentile_cont(0.5) WITHIN GROUP (ORDER BY (notes->>'details_ms')::int),
                    count(*) FILTER (WHERE status = 'failed')
                FROM opening_fetches WHERE {_since()}
                GROUP BY source ORDER BY source""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Job-openings descriptions read on demand",
            "openings.description_fetch_ms: opened (or added as a job) before a sync read it",
            ["source", "n", "p50 ms", "p95 ms", "max ms"],
            await _rows(
                session,
                f"""SELECT source, {stat(v="description_fetch_ms")}
                FROM openings
                WHERE description_fetch_ms IS NOT NULL AND {_since("description_fetched_at")}
                GROUP BY source ORDER BY source""",
                days,
            ),
        )
    )
    s.append(
        Section(
            "Global search calls (JSearch)",
            "jsearch_calls: each real call (cached pages make none); credits this calendar "
            "month are the budget (JSEARCH_MONTHLY_CREDITS)",
            ["status", "trigger", "n", "credits", "jobs", "p50 ms", "max ms", "credits this month"],
            await _rows(
                session,
                f"""SELECT status, trigger, count(*), sum(credits), sum(jobs),
                    round(percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms)),
                    max(duration_ms),
                    (SELECT coalesce(sum(credits), 0) FROM jsearch_calls
                     WHERE created_at >= date_trunc('month', now() AT TIME ZONE 'UTC')
                                         AT TIME ZONE 'UTC')
                FROM jsearch_calls WHERE {_since()}
                GROUP BY status, trigger ORDER BY status, trigger""",
                days,
            ),
        )
    )
    return s


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool | str):
        return str(value)
    if isinstance(value, int | float | Decimal):
        number = float(value)
        # Small values keep one decimal (e.g. 9.5 hits, 31.3 ms); the rest are whole.
        if abs(number) < 100 and number % 1:
            return f"{number:.1f}"
        return f"{number:,.0f}"
    return str(value)


def render(sections: list[Section], days: int) -> str:
    return "\n".join(
        [
            f"Timings for the last {days} days (all times in milliseconds)",
            *format_sections(sections),
        ]
    )


def format_sections(sections: list[Section]) -> list[str]:
    """Each section as an aligned text table (also used by `make api-calls`)."""
    out: list[str] = []
    for section in sections:
        out += ["", f"== {section.title}", f"   {section.note}"]
        cells = [section.columns] + [[_cell(v) for v in row] for row in section.rows]
        if len(cells) == 1:
            out.append("   (no data)")
            continue
        widths = [max(len(r[i]) for r in cells) for i in range(len(section.columns))]
        for i, row in enumerate(cells):
            line = "  ".join(
                v.ljust(w) if j < 2 or not v[:1].isdigit() else v.rjust(w)
                for j, (v, w) in enumerate(zip(row, widths, strict=True))
            )
            out.append("   " + line.rstrip())
            if i == 0:
                out.append("   " + "  ".join("-" * w for w in widths))
    return out
