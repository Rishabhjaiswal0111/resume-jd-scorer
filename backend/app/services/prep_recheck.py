"""Stored YouTube data: re-checked before 30 days, never kept longer (ADR-0011).

YouTube's Developer Policies (III.E.4, read 2026-11-26) allow API data fetched with a key
to be stored for at most 30 days, after which it must be refreshed or deleted. Packs keep
their videos for good (searches cost credits), so:

- `run_due()`: a gathering still in use (a job's latest ready pack, or the one approved for
  candidates) whose videos are `prep_video_recheck_days` old is re-checked with videos.list
  (1 unit per 50 videos, from the general quota; no search). Each video gets its current
  title, length and views, and the content rules run again: a video now removed, private,
  age-restricted, ... is deleted (and logged with the reason in searches[].dropped). A
  refused re-check is retried after `prep_recheck_retry_hours`.
- `housekeeping()`: whatever was not renewed within VIDEO_KEEP_DAYS is deleted (packs no
  longer in use, or a re-check YouTube kept refusing); YouTube titles copied elsewhere
  (drop log, hidden items, reports, engagement events) are renewed from a checked row or
  replaced by "YouTube video". The link itself is kept. Old api_calls rows are purged.

Every request is recorded in api_calls with trigger "recheck". No DB transaction is held
during the YouTube call (ADR-0007).
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.call_context import calls_for
from app.core.config import Settings
from app.core.logging import get_logger
from app.db.models import PrepFetch, PrepResource
from app.prep.content import video_reason
from app.prep.providers import Found, ProviderError, YouTube
from app.services.prep_service import MAX_DROPPED_LOGGED, VIDEO_KEEP_DAYS

log = get_logger(__name__)

NO_TITLE = "YouTube video"
CLAIM_MINUTES = 15  # a crashed re-check is picked up again after this
MAX_RECHECKS_LOGGED = 12

# A ready gathering in use, with a video due: claimed by pushing recheck_after forward.
_CLAIM = text(
    """UPDATE prep_fetches SET recheck_after = now() + make_interval(mins => :claim)
       WHERE id = (
         SELECT f.id FROM prep_fetches f
         WHERE f.status = 'ready'
           AND (f.recheck_after IS NULL OR f.recheck_after < now())
           AND (EXISTS (SELECT 1 FROM jobs j WHERE j.prep_approved_fetch_id = f.id)
                OR f.id = (SELECT l.id FROM prep_fetches l
                           WHERE l.job_id = f.job_id AND l.job_candidate_id IS NULL
                             AND l.status = 'ready'
                           ORDER BY l.created_at DESC LIMIT 1))
           AND EXISTS (SELECT 1 FROM prep_resources r
                       WHERE r.fetch_id = f.id AND r.provider = 'youtube'
                         AND r.checked_at < :due)
         ORDER BY f.created_at
         LIMIT 1
         FOR UPDATE SKIP LOCKED)
       RETURNING id, job_id"""
)

# Copies of YouTube titles outside prep_resources: renewed from a row checked within the
# window, else replaced: (table, url column, title column, time column).
_TITLE_COPIES = (
    ("prep_hidden_items", "url", "title", "created_at"),
    ("prep_reports", "url", "title", "created_at"),
    ("prep_events", "item_url", "item_title", "at"),
)


def video_id(url: str) -> str | None:
    values = parse_qs(urlparse(url).query).get("v")
    return values[0] if values else None


class VideoRecheck:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        http: httpx.AsyncClient,
        youtube_key: str | None,
    ) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._http = http
        self._key = youtube_key

    async def run_due(self) -> bool:
        """Re-check one due gathering. False when none is due (or there's no key)."""
        if not self._key:
            return False  # nothing can be renewed; housekeeping() deletes what expires
        due = datetime.now(UTC) - timedelta(days=self._settings.prep_video_recheck_days)
        async with self._sessionmaker() as session:
            claim = (
                await session.execute(_CLAIM, {"due": due, "claim": CLAIM_MINUTES})
            ).one_or_none()
            if claim is None:
                await session.commit()
                return False
            fetch_id, job_id = claim
            rows = list(
                (
                    await session.execute(
                        select(PrepResource).where(
                            PrepResource.fetch_id == fetch_id,
                            PrepResource.provider == "youtube",
                            PrepResource.checked_at < due,
                        )
                    )
                ).scalars()
            )
            await session.commit()
        youtube = YouTube(self._http, self._key)
        found = [
            Found(title=r.title, url=r.url, video_id=video_id(r.url), published_at=r.published_at)
            for r in rows
        ]
        with calls_for(
            "recheck", user_id=None, job_id=job_id, prep_fetch_id=fetch_id, origin="worker"
        ):
            try:
                checked = {f.url: f for f in await youtube.details(found)}
            except ProviderError as error:
                await self._retry_later(fetch_id)
                log.warning(
                    "prep_recheck_refused",
                    fetch_id=str(fetch_id),
                    code=error.code,
                    videos=len(rows),
                )
                return True
        await self._apply(fetch_id, rows, checked, youtube.units)
        return True

    async def _retry_later(self, fetch_id: UUID) -> None:
        async with self._sessionmaker() as session:
            await session.execute(
                update(PrepFetch)
                .where(PrepFetch.id == fetch_id)
                .values(
                    recheck_after=datetime.now(UTC)
                    + timedelta(hours=self._settings.prep_recheck_retry_hours)
                )
            )
            await session.commit()

    async def _apply(
        self,
        fetch_id: UUID,
        rows: list[PrepResource],
        checked: dict[str, Found],
        units: int,
    ) -> None:
        region = self._settings.prep_region
        dropped: list[tuple[PrepResource, str, str]] = []  # row, title, reason
        renewed: list[tuple[PrepResource, Found, str]] = []  # row, facts, current title
        for row in rows:
            facts = checked[row.url].facts if row.url in checked else None
            title = (facts.title if facts and facts.title else None) or row.title
            reason = (
                "unchecked"
                if facts is None
                else video_reason(
                    facts,
                    title=title,
                    published_at=row.published_at,
                    section=row.section,
                    topic=row.topic,
                    region=region,
                )
            )
            if reason:
                dropped.append((row, title, reason))
            else:
                renewed.append((row, checked[row.url], title))
        now = datetime.now(UTC)
        async with self._sessionmaker() as session:
            for row, video, title in renewed:
                await session.execute(
                    update(PrepResource)
                    .where(PrepResource.id == row.id)
                    .values(
                        title=title,
                        duration_seconds=video.duration_seconds,
                        view_count=video.view_count,
                        checked_at=now,
                    )
                )
            if dropped:
                await session.execute(
                    delete(PrepResource).where(PrepResource.id.in_([r.id for r, _, _ in dropped]))
                )
            fetch = await session.get(PrepFetch, fetch_id, with_for_update=True)
            if fetch is not None:
                fetch.searches = _after_drops(fetch.searches, dropped)
                timings = dict(fetch.timings or {})
                log_entry = {
                    "at": now.isoformat(),
                    "checked": len(rows),
                    "dropped": len(dropped),
                    "units": units,
                }
                timings["rechecks"] = [*timings.get("rechecks", []), log_entry][
                    -MAX_RECHECKS_LOGGED:
                ]
                fetch.timings = timings
                fetch.recheck_after = None
            await session.commit()
        log.info(
            "prep_rechecked",
            fetch_id=str(fetch_id),
            checked=len(rows),
            dropped=[reason for _, _, reason in dropped],
            yt_units=units,
        )

    async def housekeeping(self) -> dict[str, int]:
        """Delete what wasn't renewed in time; renew or blank copied titles; purge old
        api_calls rows. No outside call."""
        cut = datetime.now(UTC) - timedelta(days=VIDEO_KEEP_DAYS)
        done: dict[str, int] = {}
        async with self._sessionmaker() as session:
            result: Any = await session.execute(
                delete(PrepResource).where(
                    PrepResource.provider == "youtube", PrepResource.checked_at < cut
                )
            )
            done["videos_deleted"] = result.rowcount or 0
            result = await session.execute(
                text(
                    """UPDATE prep_fetches f SET searches = (
                         SELECT coalesce(jsonb_agg(
                           CASE WHEN s->>'provider' = 'youtube'
                                 AND jsonb_typeof(s->'dropped') = 'array'
                           THEN jsonb_set(s, '{dropped}', (
                             SELECT coalesce(jsonb_agg(d - 'title'), '[]'::jsonb)
                             FROM jsonb_array_elements(s->'dropped') d))
                           ELSE s END ORDER BY ord), '[]'::jsonb)
                         FROM jsonb_array_elements(f.searches) WITH ORDINALITY AS t(s, ord))
                       WHERE f.created_at < :cut
                         AND f.searches @? '$[*] ? (@.provider == "youtube").dropped[*].title'"""
                ),
                {"cut": cut},
            )
            done["drop_logs_scrubbed"] = result.rowcount or 0
            for table, url_col, title_col, at_col in _TITLE_COPIES:
                label = ", label = CASE WHEN t.label = t.item_title THEN n.title ELSE t.label END"
                result = await session.execute(
                    text(
                        f"""UPDATE {table} t SET {title_col} = n.title
                              {label if table == "prep_events" else ""}
                            FROM (
                              SELECT c.id, coalesce((
                                SELECT r.title FROM prep_resources r
                                WHERE r.url = c.{url_col} AND r.checked_at >= :cut
                                ORDER BY r.checked_at DESC LIMIT 1), :blank) AS title
                              FROM {table} c
                              WHERE c.{url_col} LIKE 'https://www.youtube.com/%'
                                AND c.{at_col} < :cut) n
                            WHERE t.id = n.id AND t.{title_col} IS DISTINCT FROM n.title"""  # noqa: S608 - fixed names
                    ),
                    {"cut": cut, "blank": NO_TITLE},
                )
                done[f"{table}_titles"] = result.rowcount or 0
            keep = self._settings.api_calls_keep_days
            if keep is not None:
                result = await session.execute(
                    text("DELETE FROM api_calls WHERE created_at < :before"),
                    {"before": datetime.now(UTC) - timedelta(days=keep)},
                )
                done["api_calls_purged"] = result.rowcount or 0
            await session.commit()
        if any(done.values()):
            log.info("prep_housekeeping", **done)
        return done


def _after_drops(
    searches: list[dict[str, Any]], dropped: list[tuple[PrepResource, str, str]]
) -> list[dict[str, Any]]:
    """The fetch's search log after the re-check deleted rows: counts stay equal to the rows
    (the cache reuses only complete results) and each drop is logged with its reason."""
    if not dropped:
        return searches
    out = []
    for search in searches:
        mine = [(r, t, why) for r, t, why in dropped if r.query == search.get("query")]
        if not mine:
            out.append(search)
            continue
        log_ = list(search.get("dropped") or [])
        for row, title, reason in mine:
            if len(log_) < MAX_DROPPED_LOGGED:
                log_.append({"title": title[:200], "url": row.url, "reason": f"recheck:{reason}"})
        out.append(
            {**search, "count": max(0, int(search.get("count") or 0) - len(mine)), "dropped": log_}
        )
    return out
