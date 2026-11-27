"""What a traced request is recorded as: never the key, always a service and operation."""

import uuid

import httpx

from app.core.call_context import calls_for, current
from app.core.http_trace import _error_reason, describe


def req(url: str, method: str = "GET") -> httpx.Request:
    return httpx.Request(method, url)


def test_youtube_operations_and_units_never_the_key() -> None:
    search = describe(
        req(
            "https://www.googleapis.com/youtube/v3/search?part=snippet&q=sql+interview"
            "&type=video&maxResults=25&key=SECRET"
        )
    )
    assert (search.service, search.operation, search.units) == ("youtube", "search.list", 1)
    assert search.detail == {"q": "sql interview", "part": "snippet", "type": "video",
                             "maxResults": "25"}  # fmt: skip
    videos = describe(
        req("https://www.googleapis.com/youtube/v3/videos?part=status&id=a,b,c&key=SECRET")
    )
    assert (videos.operation, videos.units, videos.detail["ids"]) == ("videos.list", 1, 3)
    assert "SECRET" not in str(search.detail) + str(videos.detail)


def test_other_services() -> None:
    news = describe(req("https://news.google.com/rss/search?q=%22Acme%22&hl=en"))
    assert (news.service, news.operation, news.units) == ("google_news", "rss_search", None)
    wikidata = describe(req("https://www.wikidata.org/w/api.php?action=wbsearchentities"))
    assert (wikidata.service, wikidata.operation) == ("wikimedia", "wikidata:wbsearchentities")
    summary = describe(req("https://en.wikipedia.org/api/rest_v1/page/summary/Acme"))
    assert summary.operation == "wikipedia:summary"
    site = describe(req("https://boards-api.greenhouse.io/v1/boards/acme/jobs?token=x", "GET"))
    assert (site.service, site.operation) == (
        "boards-api.greenhouse.io",
        "GET /v1/boards/acme/jobs",
    )
    assert site.detail == {}  # unknown parameters are not kept


def test_error_reason_from_google_bodies() -> None:
    body = {"error": {"code": 403, "errors": [{"reason": "quotaExceeded"}]}}
    assert _error_reason(httpx.Response(403, json=body)) == "quotaExceeded"
    assert _error_reason(httpx.Response(503, text="<html>down</html>")) is None


def test_context_narrows_and_restores() -> None:
    user, job = uuid.uuid4(), uuid.uuid4()
    assert current().trigger == "unknown"
    with calls_for("refresh", user_id=user, extra={"a": 1}):
        with calls_for("recheck", job_id=job, user_id=None, extra={"b": "x"}):
            inner = current()
            assert (inner.trigger, inner.user_id, inner.job_id) == ("recheck", None, job)
            assert inner.extra == {"a": "1", "b": "x"}
        assert (current().trigger, current().user_id, current().job_id) == ("refresh", user, None)
    assert current().trigger == "unknown"
