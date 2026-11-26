"""Google News RSS and YouTube Data API parsing / errors, without the network.

google_news_react.xml is a real response (2026-11-24) to the query the rules build for the
demo frontend job. The YouTube payloads follow the documented search.list / videos.list
response shapes (developers.google.com/youtube/v3/docs); no key was available to record
real ones.
"""

import json
from datetime import UTC
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.prep.content import VideoFacts
from app.prep.providers import (
    GoogleNews,
    ProviderError,
    YouTube,
    apply_video_details,
    parse_google_news_rss,
    parse_iso_duration,
    parse_youtube_search,
)
from app.prep.queries import PrepQuery

FIXTURES = Path(__file__).parents[1] / "fixtures" / "prep"
RSS = (FIXTURES / "google_news_react.xml").read_text()

REACT_NEWS = PrepQuery(
    "google_news",
    "skill",
    "React",
    '"React" (frontend OR TypeScript OR HTML OR Jest)',
    recency_days=30,
    must_contain="React",
    also_one_of=("frontend", "TypeScript", "HTML", "Jest"),
)
VIDEO_QUERY = PrepQuery("youtube", "skill", "React", "React interview questions")


def yt_search(*videos: tuple[str, str]) -> dict[str, Any]:
    return {
        "kind": "youtube#searchListResponse",
        "items": [
            {
                "kind": "youtube#searchResult",
                "id": {"kind": "youtube#video", "videoId": vid},
                "snippet": {
                    "publishedAt": "2025-03-01T10:00:00Z",
                    "title": title,
                    "channelTitle": "Some Channel",
                    "thumbnails": {
                        "default": {"url": f"https://i.ytimg.com/vi/{vid}/default.jpg"},
                        "medium": {"url": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"},
                    },
                },
            }
            for vid, title in videos
        ],
    }


def yt_videos(*details: tuple[str, str, str]) -> dict[str, Any]:
    return {
        "items": [
            {"id": vid, "contentDetails": {"duration": dur}, "statistics": {"viewCount": views}}
            for vid, dur, views in details
        ]
    }


async def http_with(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# ------------------------------------------------------------------ Google News


def test_rss_parsing_on_a_real_feed() -> None:
    items = parse_google_news_rss(RSS)
    assert len(items) == 31
    for item in items:
        assert item.url.startswith("https://news.google.com/")
        assert item.published_at is not None and item.published_at.tzinfo == UTC
        assert item.source_name
        assert not item.title.endswith(f" - {item.source_name}")  # publisher moved out


async def test_news_search_keeps_only_on_topic_headlines_in_google_order() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text=RSS)

    async with await http_with(handler) as http:
        items = await GoogleNews(http).search(REACT_NEWS, 3)
    assert seen[0].url.params["q"].endswith(" when:30d")
    assert len(items) == 3
    for item in items:  # every kept headline names React AND a co-skill
        assert "React" in item.title
        assert any(w.lower() in item.title.lower() for w in REACT_NEWS.also_one_of)
    # Real noise in this very feed is dropped.
    all_titles = [i.title for i in parse_google_news_rss(RSS)]
    noise = [t for t in all_titles if " React " in t and "Leaders" in t]
    assert noise and not set(noise) & {i.title for i in items}


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(429), "rate_limited"),
        (httpx.Response(503), "http_503"),
        (httpx.Response(200, text="<html>not rss"), "bad_response"),
    ],
)
async def test_news_errors_become_codes(response: httpx.Response, code: str) -> None:
    async with await http_with(lambda _: response) as http:
        with pytest.raises(ProviderError) as error:
            await GoogleNews(http).search(REACT_NEWS, 3)
    assert error.value.code == code


# ------------------------------------------------------------------ YouTube


@pytest.mark.parametrize(
    ("value", "seconds"),
    [("PT12M3S", 723), ("PT1H2M3S", 3723), ("PT45S", 45), ("P1DT1S", 86401), ("P0D", None)],
)
def test_iso_durations(value: str, seconds: int | None) -> None:
    assert parse_iso_duration(value) == seconds
    assert parse_iso_duration(None) is None and parse_iso_duration("garbage") is None


def test_search_results_are_plain_text_with_safe_links() -> None:
    data = yt_search(("abc123DEF45", "Top 10 React &amp; Redux Questions &#39;2025&#39;"))
    data["items"].append({"id": {"kind": "youtube#channel", "channelId": "UCx"}, "snippet": {}})
    data["items"][0]["snippet"]["thumbnails"]["medium"]["url"] = "https://evil.example/x.jpg"
    [video] = parse_youtube_search(data)
    assert video.title == "Top 10 React & Redux Questions '2025'"
    assert video.url == "https://www.youtube.com/watch?v=abc123DEF45"
    # A thumbnail from anywhere but YouTube's image host is dropped; "default" is next.
    assert video.thumbnail_url is None or video.thumbnail_url.startswith("https://i.ytimg.com/")


def test_details_record_youtube_facts_and_drop_nothing() -> None:
    """The content rules decide what is shown (each drop has a reason); details only add
    what YouTube states, and mark a video missing from the answer."""
    found = parse_youtube_search(
        yt_search(("aaaaaaaaaaa", "good"), ("bbbbbbbbbbb", "age-gated"), ("ddddddddddd", "gone"))
    )
    details = {
        "items": [
            {
                "id": "aaaaaaaaaaa",
                "contentDetails": {"duration": "PT14M2S"},
                "statistics": {"viewCount": "120034"},
                "status": {"privacyStatus": "public", "embeddable": True},
                "snippet": {"categoryId": "27", "liveBroadcastContent": "none"},
            },
            {
                "id": "bbbbbbbbbbb",
                "contentDetails": {
                    "duration": "PT9M",
                    "contentRating": {"ytRating": "ytAgeRestricted"},
                    "regionRestriction": {"blocked": ["IN"]},
                },
                "status": {"privacyStatus": "unlisted", "embeddable": False},
                "snippet": {"categoryId": "10", "liveBroadcastContent": "upcoming"},
            },
        ]
    }
    good, gated, gone = apply_video_details(found, details)
    assert (good.duration_seconds, good.view_count) == (842, 120034)
    assert good.facts == VideoFacts(
        duration_seconds=842,
        view_count=120034,
        category_id="27",
        privacy="public",
        embeddable=True,
        live="none",
    )
    assert gated.facts == VideoFacts(
        duration_seconds=540,
        category_id="10",
        age_restricted=True,
        privacy="unlisted",
        embeddable=False,
        live="upcoming",
        region_blocked=("IN",),
    )
    assert gone.facts == VideoFacts(returned=False)


async def test_details_ask_50_ids_per_call() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json={"items": []})

    found = parse_youtube_search(yt_search(*((f"v{n:010d}", "t") for n in range(120))))
    async with await http_with(handler) as http:
        youtube = YouTube(http, "k")
        await youtube.details(found)
    assert [len(c.url.params["id"].split(",")) for c in calls] == [50, 50, 20]
    assert youtube.units == 3
    assert calls[0].url.params["part"] == "contentDetails,statistics,status,snippet"


async def test_youtube_search_sends_key_in_header_and_counts_quota() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/search"):
            return httpx.Response(200, json=yt_search(("aaaaaaaaaaa", "React interview")))
        return httpx.Response(200, json=yt_videos(("aaaaaaaaaaa", "PT10M", "5")))

    async with await http_with(handler) as http:
        youtube = YouTube(http, "secret-key")
        found = await youtube.search(VIDEO_QUERY, 25)
        [video] = await youtube.details(found)
    assert video.duration_seconds == 600
    assert (youtube.units, youtube.searches) == (2, 1)  # 1 unit each; searches counted apart
    for request in requests:
        assert request.headers["X-Goog-Api-Key"] == "secret-key"
        assert "secret-key" not in str(request.url)  # never in a URL that could be logged
    assert requests[0].url.params["safeSearch"] == "strict"
    assert requests[0].url.params["type"] == "video"
    assert requests[0].url.params["videoEmbeddable"] == "true"  # it must play in our page
    assert requests[0].url.params["maxResults"] == "25"


@pytest.mark.parametrize(
    ("reason", "code"),
    [("quotaExceeded", "quota_exceeded"), ("keyInvalid", "bad_key"), ("other", "http_403")],
)
async def test_youtube_errors_become_codes(reason: str, code: str) -> None:
    body = {"error": {"code": 403, "errors": [{"reason": reason}]}}
    async with await http_with(lambda _: httpx.Response(403, text=json.dumps(body))) as http:
        with pytest.raises(ProviderError) as error:
            await YouTube(http, "k").search(VIDEO_QUERY, 6)
    assert error.value.code == code


async def test_youtube_without_a_key_never_calls_out() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    async with await http_with(handler) as http:
        youtube = YouTube(http, None)
        with pytest.raises(ProviderError) as error:
            await youtube.search(VIDEO_QUERY, 6)
    assert error.value.code == "not_configured" and youtube.units == 0


@pytest.mark.parametrize("body", ["[1, 2]", '{"error": {"errors": ["x"]}}', '{"error": 5}', ""])
async def test_odd_youtube_error_bodies_are_a_status_code(body: str) -> None:
    async with await http_with(lambda _: httpx.Response(503, text=body)) as http:
        with pytest.raises(ProviderError) as error:
            await YouTube(http, "k").search(VIDEO_QUERY, 6)
    assert error.value.code == "http_503"
