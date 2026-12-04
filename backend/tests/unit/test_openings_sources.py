"""Careers-site connectors against fake sites shaped like the real responses (checked
live on 2026-11-26): region + window filtering, paging, retries, parsing."""

import html
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.openings import config, sources
from app.openings.config import Company
from app.openings.text import (
    html_to_text,
    parse_closing,
    parse_successfactors_date,
    parse_workday_posted,
)

NOW = datetime(2026, 11, 26, 9, 0, tzinfo=UTC)
REGION = config.load().companies.region
WINDOW = sources.Window(now=NOW, since=NOW - timedelta(days=7), cap=100, region=REGION)

Handler = Callable[[httpx.Request], httpx.Response]


def client(handler: Handler) -> sources.PoliteClient:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return sources.PoliteClient(http, gap=0, max_wait=0)


def company(**kw: Any) -> Company:
    return Company(key="acme", name="Acme", sector="Tech", **kw)


def days_ago(n: float) -> str:
    return (NOW - timedelta(days=n)).isoformat()


async def test_greenhouse_keeps_recent_openings_in_the_region() -> None:
    jobs = [
        {
            "id": 1,
            "title": "Business Analyst",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
            "location": {"name": "Bengaluru, Karnataka"},
            "first_published": days_ago(1),
            "departments": [{"name": "Strategy"}],
            "content": html.escape("<p>MBA preferred</p><ul><li>SQL</li></ul>"),
        },
        {  # too old
            "id": 2,
            "title": "Analyst",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
            "location": {"name": "Mumbai"},
            "first_published": days_ago(10),
        },
        {  # not in India, but one office is
            "id": 3,
            "title": "Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/3",
            "location": {"name": "Remote"},
            "offices": [{"location": "Pune, India"}],
            "first_published": days_ago(2),
        },
        {  # elsewhere
            "id": 4,
            "title": "Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/4",
            "location": {"name": "London, United Kingdom"},
            "first_published": days_ago(1),
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/boards/acme/jobs"
        assert request.url.params["content"] == "true"
        return httpx.Response(200, json={"jobs": jobs})

    got = await sources.fetch(company(source="greenhouse", board="acme"), client(handler), WINDOW)
    assert [p.external_id for p in got.postings] == ["1", "3"]  # newest first
    first = got.postings[0]
    assert first.department == "Strategy"
    assert first.description == "MBA preferred\n\n• SQL"
    assert got.complete and got.requests == 1


def _workday_handler(pages: list[list[dict[str, Any]]], facets: list[dict[str, Any]]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["accept"] == "application/json"
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "jobPostingInfo": {
                        "jobDescription": "<p>PGDM or MBA</p>",
                        "location": "IN - Bengaluru",
                        "additionalLocations": ["IN - Pune"],
                        "externalUrl": "https://acme.wd5.myworkdayjobs.com/Ext/job/x_R1",
                    }
                },
            )
        body = json.loads(request.content)
        if body["limit"] == 1:
            return httpx.Response(200, json={"total": 99, "jobPostings": [], "facets": facets})
        assert body["appliedFacets"]
        page = pages[body["offset"] // sources.WORKDAY_PAGE]
        return httpx.Response(200, json={"total": 99, "jobPostings": page})

    return handler


def _wd(n: int, posted: str) -> dict[str, Any]:
    return {
        "title": f"Associate {n}",
        "externalPath": f"/job/Bengaluru/Associate_R{n}",
        "locationsText": "Bengaluru, India",
        "postedOn": posted,
        "bulletFields": [f"R{n}"],
    }


WD = {"source": "workday", "tenant": "acme", "pod": "wd5", "site": "Ext"}


async def test_workday_reads_pages_out_of_date_order_and_filters_by_age() -> None:
    facets = [
        {
            "facetParameter": "locationCountry",
            "values": [{"descriptor": "India", "id": "in1"}, {"descriptor": "Japan", "id": "jp"}],
        }
    ]
    # Like Accenture: not newest first, so an old page doesn't end the walk.
    full = [_wd(i, "Posted 30+ Days Ago") for i in range(20)]
    pages = [
        [_wd(100, "Posted Today"), *full[:19]],
        full,
        [
            _wd(101, "Posted Yesterday"),
            _wd(102, "Posted 3 Days Ago"),
            _wd(103, "Posted 8 Days Ago"),
        ],
    ]
    got = await sources.fetch(company(**WD), client(_workday_handler(pages, facets)), WINDOW)
    assert [p.external_id for p in got.postings] == ["R100", "R101", "R102"]
    assert (
        got.postings[0].url == "https://acme.wd5.myworkdayjobs.com/Ext/job/Bengaluru/Associate_R100"
    )
    assert got.postings[0].description is None and got.postings[0].detail_ref
    assert got.complete  # the last page was short
    assert got.requests == 4

    detail = await sources.fetch_detail(company(**WD), client(_workday_handler([], [])), "/job/x")
    assert detail is not None
    assert detail.description == "PGDM or MBA"
    assert detail.location == "IN - Bengaluru, IN - Pune"


def test_workday_region_filter_falls_back_to_place_names() -> None:
    facets = [
        {
            "facetParameter": "locations",
            "values": [
                {"descriptor": "India, Bangalore", "id": "a"},
                {"descriptor": "Gurugram, DLF Downtown", "id": "b"},
                {"descriptor": "Austin, Texas", "id": "c"},
            ],
        }
    ]
    assert sources.workday_region_facet(facets, REGION) == {"locations": ["a", "b"]}
    assert sources.workday_region_facet([], REGION) == {}


async def test_workday_without_a_region_filter_is_an_error() -> None:
    with pytest.raises(sources.SourceError) as error:
        await sources.fetch(company(**WD), client(_workday_handler([], [])), WINDOW)
    assert error.value.code == "no_region_filter"


async def test_rate_limits_are_retried_with_retry_after() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json={"jobs": []})

    http = client(handler)
    got = await sources.fetch(company(source="greenhouse", board="acme"), http, WINDOW)
    assert got.postings == [] and http.requests == 3


async def test_a_site_that_keeps_refusing_gives_a_coded_error() -> None:
    http = client(lambda _: httpx.Response(429))
    with pytest.raises(sources.SourceError) as error:
        await sources.fetch(company(source="ashby", board="acme"), http, WINDOW)
    assert error.value.code == "rate_limited"
    assert http.requests == 4  # 1 + 3 retries

    with pytest.raises(sources.SourceError) as error:
        await sources.fetch(
            company(source="ashby", board="acme"), client(lambda _: httpx.Response(404)), WINDOW
        )
    assert error.value.code == "http_404"

    with pytest.raises(sources.SourceError) as error:
        await sources.fetch(
            company(source="ashby", board="acme"),
            client(lambda _: httpx.Response(200, text="<html>")),
            WINDOW,
        )
    assert error.value.code == "bad_response"


async def test_dropped_connections_are_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.RemoteProtocolError("Server disconnected", request=request)
        return httpx.Response(200, json=[])

    got = await sources.fetch(company(source="lever", board="acme"), client(handler), WINDOW)
    assert got.postings == [] and calls["n"] == 2


RSS = """<?xml version="1.0" encoding="UTF-8" ?><rss version="2.0"><channel>
<item><title>Executive - Assurance - Audit (Mumbai, MH, IN, 400028)</title>
<description>&lt;p&gt;Requisition Id: 1&lt;/p&gt;</description>
<pubDate>Thu, 26 Nov 2026 2:01:00 GMT</pubDate>
<link>https://careers.example.com/job/Mumbai-Executive/1452069333/?feedId=null&amp;utm_source=J2WRSS</link>
</item>
<item><title>Analyst (Gurugram, Northern)</title><description>x</description>
<pubDate>Wed, 25 Nov 2026 2:01:00 GMT</pubDate>
<link>https://careers.example.com/job/Gurugram-Analyst/1452/</link></item>
<item><title>Manager (Indianapolis, IN, US, 46204)</title><description>x</description>
<pubDate>Wed, 25 Nov 2026 2:01:00 GMT</pubDate>
<link>https://careers.example.com/job/Indy/99999/</link></item>
</channel></rss>"""


async def test_successfactors_rss() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["keywords"])
        return httpx.Response(200, text=RSS)

    sf = {"source": "successfactors", "host": "careers.example.com", "keywords": ["India", "Tax"]}
    got = await sources.fetch(company(**sf), client(handler), WINDOW)
    assert seen == ["India", "Tax"]
    # Each once despite two feeds; Gurugram is a listed place; Indianapolis, IN is not India.
    assert [p.external_id for p in got.postings] == ["1452069333", "1452"]
    p = got.postings[0]
    assert p.title == "Executive - Assurance - Audit"
    assert p.location == "Mumbai, MH, IN, 400028"
    assert p.url == "https://careers.example.com/job/Mumbai-Executive/1452069333/"
    assert p.detail_ref == p.url  # its page has the closing date
    assert p.raw is not None and p.raw["pubDate"] == "Thu, 26 Nov 2026 2:01:00 GMT"
    assert not got.complete  # a feed only shows its newest items

    # An employer whose feed never names the country: every item counts.
    got = await sources.fetch(company(**sf, assume_region=True), client(handler), WINDOW)
    assert len(got.postings) == 3


async def test_amazon_pages_until_a_page_has_nothing_recent() -> None:
    def job(n: int, day: int) -> dict[str, Any]:
        return {
            "id_icims": str(n),
            "title": f"Program Manager {n}",
            "job_path": f"/en/jobs/{n}",
            "posted_date": f"November {day}, 2026",
            "normalized_location": "Bengaluru, KA, IND",
            "job_category": "Operations",
            "description": "<p>Run things</p>",
            "basic_qualifications": "- MBA",
        }

    offsets: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        offsets.append(request.url.params["offset"])
        assert request.url.params["normalized_country_code[]"] == "IND"
        if request.url.params["offset"] == "0":
            # Loosely ordered: an old one in the middle doesn't stop the walk.
            jobs = [job(i, 25 if i != 5 else 10) for i in range(100)]
        else:
            jobs = [job(1000 + i, 1) for i in range(100)]
        return httpx.Response(200, json={"hits": 200, "jobs": jobs})

    got = await sources.fetch(company(source="amazon"), client(handler), WINDOW)
    assert offsets == ["0", "100"]
    assert len(got.postings) == 99 and got.complete
    assert got.postings[0].description == "Run things\n\nBasic qualifications\n- MBA"


async def test_the_cap_cuts_and_marks_incomplete() -> None:
    jobs = [
        {
            "id": f"j{i}",
            "title": "Analyst",
            "jobUrl": f"https://jobs.ashbyhq.com/acme/{i}",
            "location": "Bengaluru",
            "publishedAt": days_ago(i / 10),
        }
        for i in range(10)
    ]
    got = await sources.fetch(
        company(source="ashby", board="acme", max_openings=3),
        client(lambda _: httpx.Response(200, json={"jobs": jobs})),
        WINDOW,
    )
    assert [p.external_id for p in got.postings] == ["j0", "j1", "j2"]
    assert not got.complete


def test_html_to_text_and_dates() -> None:
    assert html_to_text("<p>One</p><p></p><p>Two <b>bold</b></p><script>x()</script>") == (
        "One\n\nTwo bold"
    )
    assert parse_workday_posted("Posted Today", NOW) == datetime(2026, 11, 26, tzinfo=UTC)
    assert parse_workday_posted("Posted Yesterday", NOW) == datetime(2026, 11, 25, tzinfo=UTC)
    assert parse_workday_posted("Posted 3 Days Ago", NOW) == datetime(2026, 11, 23, tzinfo=UTC)
    assert parse_workday_posted("Posted 30+ Days Ago", NOW) == datetime(2026, 10, 26, tzinfo=UTC)
    assert parse_workday_posted(None, NOW) is None


def test_closing_dates() -> None:
    day = parse_closing("2026-12-03")
    assert day is not None and day.isoformat() == "2026-12-03T23:59:59.999999+00:00"
    exact = parse_closing("2026-12-11T05:00:00+00:00")
    assert exact is not None and exact.hour == 5
    assert parse_closing("") is None and parse_closing("soon") is None
    sf = parse_successfactors_date("Mon Nov 30 18:30:00 UTC 2026")
    assert sf is not None and sf.isoformat() == "2026-11-30T18:30:00+00:00"


SF_PAGE = """<html><head><meta property="og:title" content="Tax Analyst" /></head><body>
<span itemprop="jobLocation"><meta itemprop="addressLocality" content="Noida">
<meta itemprop="postalCode" content="201301"></span>
<meta itemprop="datePosted" content="Thu Nov 26 02:01:00 UTC 2026">
<meta itemprop="validThrough" content="Mon Nov 30 18:30:00 UTC 2026"></body></html>"""


async def test_successfactors_job_page_gives_the_dates() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "careers.example.com"
        return httpx.Response(200, text=SF_PAGE)

    sf = company(source="successfactors", host="careers.example.com", keywords=["India"])
    got = await sources.fetch_detail(
        sf, client(handler), "https://careers.example.com/job/Noida-Tax/1452/"
    )
    assert got is not None and got.description == ""  # the feed already had it
    assert got.closes_at is not None and got.closes_at.isoformat() == "2026-11-30T18:30:00+00:00"
    assert got.posted_at is not None and got.posted_at.hour == 2
    assert got.raw["postalCode"] == "201301"
    # Only the company's own site is read.
    with pytest.raises(sources.SourceError):
        await sources.fetch_detail(sf, client(handler), "https://elsewhere.example.com/job/1/")


def test_workday_location_falls_back_to_the_link() -> None:
    path = "/job/Mumbai-Goregaon/Audit-and-Assurance_DB_007984"
    assert sources.workday_location("Mumbai Goregaon, India", path) == "Mumbai Goregaon, India"
    assert sources.workday_location("2 Locations", path) == "Mumbai Goregaon"
    assert sources.workday_location("", "/job/Bengaluru/Security-Architect_1") == "Bengaluru"
    assert sources.workday_location(None, "/odd") == ""


def test_html_to_text_drops_placeholder_list_items() -> None:
    # Seen on a live careers site: an empty list item rendered as "undefined".
    with_placeholder = html_to_text("<ul><li>Lead</li><li>undefined</li><li>Ship</li></ul>")
    assert with_placeholder == html_to_text("<ul><li>Lead</li><li>Ship</li></ul>")
