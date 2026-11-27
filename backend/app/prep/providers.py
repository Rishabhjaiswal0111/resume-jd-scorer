"""Where prep material comes from: Google News (RSS, no key) and YouTube (Data API v3).

Everything a provider returns is untrusted text from the internet: titles are plain text
(HTML entities decoded, never rendered as HTML), links must be http(s), and thumbnails
only come from YouTube's image host.

Errors are `ProviderError(code)`, never a crash: one source being down (or out of quota)
must not stop the rest of the pack. Codes: not_configured, rate_limited, quota_exceeded,
bad_key, timeout, http_<status>, bad_response.

The YouTube key goes in the X-Goog-Api-Key header, not the URL, so an error message
that includes the request URL can't leak it into logs or the database.
"""

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from app.prep.content import VideoFacts
from app.prep.queries import PrepQuery, title_matches

GOOGLE_NEWS_URL = "https://news.google.com/rss/search"
YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
YOUTUBE_CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"
# Quota (developers.google.com/youtube/v3/determine_quota_cost, read 2026-11-26): search.list
# costs 1 unit from its own "Search Queries" bucket (default 100 calls a day); videos.list 1
# unit per call. Searches are counted separately so either limit can be checked.
YOUTUBE_SEARCH_UNITS = 1
YOUTUBE_VIDEOS_UNITS = 1  # per videos.list call (up to 50 ids)
YOUTUBE_IDS_PER_CALL = 50
MAX_FEED_BYTES = 2_000_000
USER_AGENT = "jd-scorer/0.1 (interview prep)"

_ISO_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")
_THUMB_HOSTS = ("https://i.ytimg.com/",)


class ProviderError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code


@dataclass(frozen=True)
class Found:
    title: str
    url: str
    source_name: str | None = None
    published_at: datetime | None = None
    thumbnail_url: str | None = None
    duration_seconds: int | None = None
    view_count: int | None = None
    video_id: str | None = None
    facts: VideoFacts | None = None  # videos only, from videos.list (content rules)
    checked_at: datetime | None = None  # a stored result: when the source last confirmed it


def _http_url(value: str | None) -> str | None:
    value = (value or "").strip()
    return value if value.startswith(("https://", "http://")) else None


def _text(value: str | None, limit: int = 300) -> str:
    return " ".join(html.unescape(value or "").split())[:limit]


# ---------------------------------------------------------------------- Google News


def parse_google_news_rss(xml_text: str) -> list[Found]:
    """RSS <item>s -> Found. The title's trailing " - Publisher" is moved to source_name."""
    root = ET.fromstring(xml_text)  # noqa: S314 - see module docstring
    found: list[Found] = []
    for item in root.iter("item"):
        url = _http_url(item.findtext("link"))
        title = _text(item.findtext("title"))
        source = _text(item.findtext("source"), 120) or None
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].rstrip()
        published: datetime | None = None
        if pub := item.findtext("pubDate"):
            try:
                published = parsedate_to_datetime(pub).astimezone(UTC)
            except (TypeError, ValueError):
                published = None
        if url and title:
            found.append(Found(title=title, url=url, source_name=source, published_at=published))
    return found


class GoogleNews:
    name = "google_news"

    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def search(self, query: PrepQuery, limit: int) -> list[Found]:
        q = query.query + (f" when:{query.recency_days}d" if query.recency_days else "")
        try:
            response = await self._http.get(
                GOOGLE_NEWS_URL,
                params={"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"},
                headers={"User-Agent": USER_AGENT},
            )
        except httpx.TimeoutException as error:
            raise ProviderError("timeout") from error
        except httpx.HTTPError as error:
            raise ProviderError("http_error", type(error).__name__) from error
        if response.status_code == 429:
            raise ProviderError("rate_limited")
        if response.status_code != 200:
            raise ProviderError(f"http_{response.status_code}")
        if len(response.content) > MAX_FEED_BYTES:
            raise ProviderError("bad_response", "feed too large")
        try:
            items = parse_google_news_rss(response.text)
        except ET.ParseError as error:
            raise ProviderError("bad_response", "not RSS") from error
        # Google's relevance order is kept: `when:Nd` already limits it to recent news.
        return [i for i in items if title_matches(i.title, query)][:limit]


# ---------------------------------------------------------------------- YouTube


def parse_iso_duration(value: str | None) -> int | None:
    """'PT1H2M3S' -> 3723. None when missing or unparseable (live streams: 'P0D')."""
    match = _ISO_DURATION.match(value or "")
    if not match or not any(match.groups()):
        return None
    days, hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return total or None


def parse_youtube_search(data: dict[str, Any]) -> list[Found]:
    found: list[Found] = []
    for item in data.get("items") or []:
        video_id = (item.get("id") or {}).get("videoId")
        snippet = item.get("snippet") or {}
        if not isinstance(video_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", video_id):
            continue
        thumbs = snippet.get("thumbnails") or {}
        thumb = next(
            (
                (thumbs.get(size) or {}).get("url")
                for size in ("medium", "high", "default")
                if (thumbs.get(size) or {}).get("url")
            ),
            None,
        )
        published = None
        if raw := snippet.get("publishedAt"):
            try:
                published = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                published = None
        title = _text(snippet.get("title"))
        if not title:
            continue
        found.append(
            Found(
                title=title,
                url=f"https://www.youtube.com/watch?v={video_id}",
                source_name=_text(snippet.get("channelTitle"), 120) or None,
                published_at=published,
                thumbnail_url=thumb if thumb and thumb.startswith(_THUMB_HOSTS) else None,
                video_id=video_id,
            )
        )
    return found


def _region(details: dict[str, Any]) -> tuple[tuple[str, ...] | None, tuple[str, ...]]:
    restriction = details.get("regionRestriction") or {}
    allowed = restriction.get("allowed")
    blocked = restriction.get("blocked") or []
    return (
        tuple(str(c) for c in allowed) if isinstance(allowed, list) else None,
        tuple(str(c) for c in blocked) if isinstance(blocked, list) else (),
    )


def apply_video_details(found: list[Found], data: dict[str, Any]) -> list[Found]:
    """Add what YouTube states about each video (duration, views, category, age rating,
    privacy, embeddable, live, region). Nothing is dropped here: the content rules decide
    (app/prep/content.py), so every drop has a recorded reason. A video missing from the
    answer (removed, private) is marked returned=False."""
    details = {item.get("id"): item for item in data.get("items") or []}
    out: list[Found] = []
    for video in found:
        item = details.get(video.video_id)
        if item is None:
            out.append(replace(video, facts=VideoFacts(returned=False)))
            continue
        content = item.get("contentDetails") or {}
        status = item.get("status") or {}
        snippet = item.get("snippet") or {}
        seconds = parse_iso_duration(content.get("duration"))
        views_raw = (item.get("statistics") or {}).get("viewCount")
        views = int(views_raw) if isinstance(views_raw, str) and views_raw.isdigit() else None
        allowed, blocked = _region(content)
        embeddable = status.get("embeddable")
        facts = VideoFacts(
            duration_seconds=seconds,
            view_count=views,
            category_id=str(snippet["categoryId"]) if snippet.get("categoryId") else None,
            age_restricted=(content.get("contentRating") or {}).get("ytRating")
            == "ytAgeRestricted",
            privacy=status.get("privacyStatus"),
            embeddable=embeddable if isinstance(embeddable, bool) else None,
            live=snippet.get("liveBroadcastContent"),
            region_allowed=allowed,
            region_blocked=blocked,
            title=_text(snippet.get("title")) or None,
            audio_language=_lang(snippet.get("defaultAudioLanguage")),
            default_language=_lang(snippet.get("defaultLanguage")),
            description=_text(snippet.get("description"), 1000) or None,
            channel_id=snippet.get("channelId")
            if isinstance(snippet.get("channelId"), str)
            else None,
        )
        out.append(replace(video, duration_seconds=seconds, view_count=views, facts=facts))
    return out


def _lang(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def apply_channel_stats(found: list[Found], data: dict[str, Any]) -> list[Found]:
    """Add each video's channel subscriber count (None when hidden or not returned)."""
    subs: dict[str, int] = {}
    for item in data.get("items") or []:
        stats = item.get("statistics") or {}
        raw = stats.get("subscriberCount")
        if not stats.get("hiddenSubscriberCount") and isinstance(raw, str) and raw.isdigit():
            subs[str(item.get("id"))] = int(raw)
    out: list[Found] = []
    for video in found:
        facts = video.facts
        if facts is not None and facts.channel_id in subs:
            facts = replace(facts, channel_subscribers=subs[facts.channel_id])
        out.append(replace(video, facts=facts))
    return out


def _youtube_error(response: httpx.Response) -> ProviderError:
    try:
        errors = response.json().get("error", {}).get("errors") or [{}]
        reason = str(errors[0].get("reason", ""))
    except (ValueError, AttributeError, TypeError, IndexError, KeyError):
        reason = ""  # any unexpected body shape: just the status code
    if reason in {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
        return ProviderError("quota_exceeded", reason)
    if reason in {"keyInvalid", "keyExpired", "forbidden", "accessNotConfigured"}:
        return ProviderError("bad_key", reason)
    return ProviderError(f"http_{response.status_code}", reason)


class YouTube:
    name = "youtube"

    def __init__(self, http: httpx.AsyncClient, api_key: str | None) -> None:
        self._http = http
        self._key = api_key
        self.units = 0  # quota spent by this instance (every request costs, even errors)
        self.searches = 0  # search.list calls: their own daily bucket

    @property
    def configured(self) -> bool:
        return bool(self._key)

    async def _get(self, url: str, params: dict[str, Any], units: int) -> dict[str, Any]:
        if not self._key:
            raise ProviderError("not_configured")
        self.units += units
        try:
            response = await self._http.get(
                url, params=params, headers={"X-Goog-Api-Key": self._key}
            )
        except httpx.TimeoutException as error:
            raise ProviderError("timeout") from error
        except httpx.HTTPError as error:
            raise ProviderError("http_error", type(error).__name__) from error
        if response.status_code != 200:
            raise _youtube_error(response)
        try:
            data = response.json()
        except ValueError as error:
            raise ProviderError("bad_response", "not JSON") from error
        if not isinstance(data, dict):
            raise ProviderError("bad_response", "not an object")
        return data

    async def search(self, query: PrepQuery, limit: int) -> list[Found]:
        """Search results in YouTube's relevance order, without duration / views yet.
        Only embeddable videos (they must play on the candidate's page)."""
        self.searches += 1
        data = await self._get(
            YOUTUBE_SEARCH_URL,
            {
                "part": "snippet",
                "type": "video",
                "q": query.query,
                "maxResults": limit,
                "relevanceLanguage": "en",
                "safeSearch": "strict",
                "videoEmbeddable": "true",
            },
            YOUTUBE_SEARCH_UNITS,
        )
        return parse_youtube_search(data)

    async def details(self, found: list[Found]) -> list[Found]:
        """Facts for every found video: one videos.list call (1 unit) per 50 ids, whatever
        the parts asked for."""
        ids = list(dict.fromkeys(f.video_id for f in found if f.video_id))
        items: list[Any] = []
        for start in range(0, len(ids), YOUTUBE_IDS_PER_CALL):
            chunk = ids[start : start + YOUTUBE_IDS_PER_CALL]
            data = await self._get(
                YOUTUBE_VIDEOS_URL,
                {
                    "part": "contentDetails,statistics,status,snippet",
                    "id": ",".join(chunk),
                    "maxResults": YOUTUBE_IDS_PER_CALL,
                },
                YOUTUBE_VIDEOS_UNITS,
            )
            items.extend(data.get("items") or [])
        return apply_video_details(found, {"items": items})

    async def channels(self, found: list[Found]) -> list[Found]:
        """Subscriber counts for the videos' channels: one channels.list call (1 unit) per
        50 channels. On any error the counts stay unknown (the rule then doesn't apply)."""
        ids = list(
            dict.fromkeys(f.facts.channel_id for f in found if f.facts and f.facts.channel_id)
        )
        items: list[Any] = []
        try:
            for start in range(0, len(ids), YOUTUBE_IDS_PER_CALL):
                data = await self._get(
                    YOUTUBE_CHANNELS_URL,
                    {
                        "part": "statistics",
                        "id": ",".join(ids[start : start + YOUTUBE_IDS_PER_CALL]),
                        "maxResults": YOUTUBE_IDS_PER_CALL,
                    },
                    YOUTUBE_VIDEOS_UNITS,
                )
                items.extend(data.get("items") or [])
        except ProviderError:
            return found
        return apply_channel_stats(found, {"items": items})
