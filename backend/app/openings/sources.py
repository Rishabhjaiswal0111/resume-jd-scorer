"""Where openings come from: each company's own careers site, read through the public
JSON / RSS the site itself uses (docs/adr/0012). No keys, no paid aggregator.

Every connector returns only openings in the configured region posted inside the window
(the last N days), newest first, at most `cap` of them. `complete` says whether that is
every such opening (so ones missing next time can be marked closed) or a cut-off view
(the cap was hit, or the source only shows its newest items, like an RSS feed).

Lists are fetched in one sync. Where the opening's own page holds more (Workday,
SmartRecruiters, Oracle: the description; Workday, Oracle, SuccessFactors: the closing
date and an exact posted date) it is read once, in the sync or when someone opens it.

Everything a source returns is kept as it came (`raw` from the list, `raw_detail` from
the opening's own page), so fields not used today can be used later without re-reading.

Errors are `SourceError(code)`: one site being down never stops the others.
Codes: timeout, network, rate_limited, http_<status>, bad_response, no_region_filter.
"""

import asyncio
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import httpx

from app.openings.config import Company, Region
from app.openings.text import (
    html_to_text,
    http_url,
    parse_closing,
    parse_epoch_ms,
    parse_iso,
    parse_long_date,
    parse_rfc822,
    parse_successfactors_date,
    parse_workday_posted,
    plain,
)

USER_AGENT = "jd-scorer/0.1 (job openings sync)"
MAX_RESPONSE_BYTES = 30_000_000
WORKDAY_PAGE = 20  # the most a Workday list returns per request
WORKDAY_MAX_PAGES = 15  # 300 postings; override per company with max_pages
MAX_PAGES = 30


class SourceError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Posting:
    external_id: str
    title: str
    url: str
    location: str
    posted_at: datetime
    department: str | None = None
    employment_type: str | None = None
    description: str | None = None  # plain text; None = fetch it later (detail_ref)
    detail_ref: str | None = None  # the opening's own page has more: read it once
    closes_at: datetime | None = None  # last moment to apply, when the site says
    raw: dict[str, Any] | None = None  # the list entry as the source returned it
    raw_detail: dict[str, Any] | None = None  # the opening's own page, once read
    # Job boards (jsearch): the real employer and the site it was posted on.
    employer: str | None = None
    publisher: str | None = None


@dataclass
class Fetched:
    postings: list[Posting]
    requests: int
    complete: bool
    notes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Detail:
    description: str  # "" = the page has none beyond what the list gave
    raw: dict[str, Any]
    location: str | None = None
    url: str | None = None
    posted_at: datetime | None = None  # exact, where the list only says "3 days ago"
    closes_at: datetime | None = None
    employment_type: str | None = None


def apply_detail(p: Posting, d: Detail) -> Posting:
    """The posting with what its own page added."""
    return replace(
        p,
        description=d.description or p.description,
        location=d.location or p.location,
        url=d.url or p.url,
        posted_at=d.posted_at or p.posted_at,
        closes_at=d.closes_at or p.closes_at,
        employment_type=d.employment_type or p.employment_type,
        raw_detail=d.raw,
    )


@dataclass(frozen=True)
class Window:
    now: datetime
    since: datetime
    cap: int
    region: Region

    def in_region(self, *locations: str | None) -> bool:
        pattern = self.region.pattern()
        return any(loc and pattern.search(loc) for loc in locations)


class PoliteClient:
    """One company's requests: one at a time, `gap` seconds apart, retrying 429 / 5xx
    with backoff (Retry-After when the site sends it). Counts every request made."""

    def __init__(
        self, client: httpx.AsyncClient, gap: float, retries: int = 3, max_wait: float = 20.0
    ) -> None:
        self._client = client
        self._gap = gap
        self._retries = retries
        self._max_wait = max_wait
        self._last = 0.0
        self.requests = 0

    async def _pause(self) -> None:
        wait = self._gap - (time.monotonic() - self._last)
        if wait > 0:
            await asyncio.sleep(wait)

    async def request(
        self,
        method: str,
        url: str,
        *,
        json: Any = None,
        params: dict[str, Any] | None = None,
        accept: str = "application/json",
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        """`headers` are added to every attempt (an API key travels only there, never in
        the URL, which api_calls records in part)."""
        headers = {"User-Agent": USER_AGENT, "Accept": accept, **(headers or {})}
        for attempt in range(self._retries + 1):
            await self._pause()
            self.requests += 1
            try:
                res = await self._client.request(
                    method, url, json=json, params=params, headers=headers
                )
            except httpx.TransportError as error:  # timeouts, resets, dropped connections
                if attempt == self._retries:
                    code = "timeout" if isinstance(error, httpx.TimeoutException) else "network"
                    raise SourceError(code, type(error).__name__) from error
                await asyncio.sleep(min(self._max_wait, 2.0 * 2**attempt))
                continue
            except httpx.HTTPError as error:
                raise SourceError("network", type(error).__name__) from error
            finally:
                self._last = time.monotonic()
            if res.status_code == 429 or res.status_code >= 500:
                if attempt == self._retries:
                    code = "rate_limited" if res.status_code == 429 else f"http_{res.status_code}"
                    raise SourceError(code)
                await asyncio.sleep(self._retry_after(res, attempt))
                continue
            if res.status_code >= 400:
                raise SourceError(f"http_{res.status_code}")
            if len(res.content) > MAX_RESPONSE_BYTES:
                raise SourceError("bad_response", "response too large")
            return res
        raise SourceError("network")  # pragma: no cover - the loop always returns or raises

    def _retry_after(self, res: httpx.Response, attempt: int) -> float:
        header = res.headers.get("retry-after", "")
        seconds = float(header) if header.replace(".", "", 1).isdigit() else 2.0 * 2**attempt
        return min(self._max_wait, seconds)

    async def json(self, method: str, url: str, **kwargs: Any) -> Any:
        res = await self.request(method, url, **kwargs)
        try:
            return res.json()
        except ValueError as error:
            raise SourceError("bad_response", "not JSON") from error

    async def text(self, url: str, **kwargs: Any) -> str:
        res = await self.request(
            "GET", url, accept="application/rss+xml, application/xml", **kwargs
        )
        return res.text


def _newest(
    postings: list[Posting], window: Window, *, complete: bool
) -> tuple[list[Posting], bool]:
    """In the window, one per id, newest first, at most `cap`."""
    seen: dict[str, Posting] = {}
    for p in postings:
        if p.posted_at >= window.since and p.external_id not in seen:
            seen[p.external_id] = p
    ordered = sorted(seen.values(), key=lambda p: p.posted_at, reverse=True)
    return ordered[: window.cap], complete and len(ordered) <= window.cap


def _first(*values: str | None) -> str | None:
    return next((v for v in values if v), None)


# ------------------------------------------------------------------ Greenhouse


async def greenhouse(company: Company, http: PoliteClient, window: Window) -> Fetched:
    data = await http.json(
        "GET",
        f"https://boards-api.greenhouse.io/v1/boards/{quote(company.board or '')}/jobs",
        params={"content": "true"},
    )
    found: list[Posting] = []
    for j in data.get("jobs") or []:
        location = plain((j.get("location") or {}).get("name"))
        offices = [plain(o.get("location") or o.get("name")) for o in j.get("offices") or []]
        url = http_url(j.get("absolute_url"))
        posted = parse_iso(j.get("first_published")) or parse_iso(j.get("updated_at"))
        if not (url and posted and window.in_region(location, *offices)):
            continue
        departments = [plain(d.get("name")) for d in j.get("departments") or []]
        found.append(
            Posting(
                external_id=str(j.get("id")),
                title=plain(j.get("title")),
                url=url,
                location=location or ", ".join(o for o in offices if o),
                posted_at=posted,
                department=_first(*departments),
                description=html_to_text(j.get("content")),
                raw=j,
            )
        )
    postings, complete = _newest(found, window, complete=True)
    return Fetched(postings, http.requests, complete)


# ------------------------------------------------------------------ Lever


def _lever_description(j: dict[str, Any]) -> str:
    parts = [j.get("descriptionPlain") or ""]
    for item in j.get("lists") or []:
        parts.append(plain(item.get("text")))
        parts.append(html_to_text(item.get("content")))
    parts.append(j.get("additionalPlain") or "")
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


async def lever(company: Company, http: PoliteClient, window: Window) -> Fetched:
    host = company.host or "api.lever.co"
    data = await http.json(
        "GET", f"https://{host}/v0/postings/{quote(company.board or '')}", params={"mode": "json"}
    )
    if not isinstance(data, list):
        raise SourceError("bad_response", "expected a list")
    found: list[Posting] = []
    for j in data:
        cats = j.get("categories") or {}
        locations = [plain(x) for x in cats.get("allLocations") or [cats.get("location")] if x]
        url = http_url(j.get("hostedUrl"))
        posted = parse_epoch_ms(j.get("createdAt"))
        in_region = j.get("country") == window.region.iso2 or window.in_region(*locations)
        if not (url and posted and in_region):
            continue
        found.append(
            Posting(
                external_id=str(j.get("id")),
                title=plain(j.get("text")),
                url=url,
                location=", ".join(locations),
                posted_at=posted,
                department=_first(plain(cats.get("department")), plain(cats.get("team"))),
                employment_type=plain(cats.get("commitment")) or None,
                description=_lever_description(j),
                raw=j,
            )
        )
    postings, complete = _newest(found, window, complete=True)
    return Fetched(postings, http.requests, complete)


# ------------------------------------------------------------------ Ashby


async def ashby(company: Company, http: PoliteClient, window: Window) -> Fetched:
    data = await http.json(
        "GET", f"https://api.ashbyhq.com/posting-api/job-board/{quote(company.board or '')}"
    )
    found: list[Posting] = []
    for j in data.get("jobs") or []:
        if j.get("isListed") is False:
            continue
        location = plain(j.get("location"))
        others = [plain(x.get("location")) for x in j.get("secondaryLocations") or []]
        country = plain(((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry"))
        url = http_url(j.get("jobUrl"))
        posted = parse_iso(j.get("publishedAt"))
        if not (url and posted and window.in_region(location, country, *others)):
            continue
        found.append(
            Posting(
                external_id=str(j.get("id")),
                title=plain(j.get("title")),
                url=url,
                location=", ".join(x for x in (location, *others) if x),
                posted_at=posted,
                department=_first(plain(j.get("department")), plain(j.get("team"))),
                employment_type=plain(j.get("employmentType")) or None,
                description=(j.get("descriptionPlain") or "").strip()
                or html_to_text(j.get("descriptionHtml")),
                raw=j,
            )
        )
    postings, complete = _newest(found, window, complete=True)
    return Fetched(postings, http.requests, complete)


# ------------------------------------------------------------------ SmartRecruiters

SMARTRECRUITERS_API = "https://api.smartrecruiters.com/v1/companies"


async def smartrecruiters(company: Company, http: PoliteClient, window: Window) -> Fetched:
    board = quote(company.board or "")
    found: list[Posting] = []
    offset, total = 0, None
    for _ in range(MAX_PAGES):
        data = await http.json(
            "GET",
            f"{SMARTRECRUITERS_API}/{board}/postings",
            params={"country": window.region.iso2.lower(), "limit": 100, "offset": offset},
        )
        items = data.get("content") or []
        total = data.get("totalFound", 0)
        for j in items:
            posted = parse_iso(j.get("releasedDate"))
            loc = j.get("location") or {}
            location = plain(loc.get("fullLocation")) or ", ".join(
                plain(loc.get(k)) for k in ("city", "region") if loc.get(k)
            )
            if not posted or not j.get("id"):
                continue
            found.append(
                Posting(
                    external_id=str(j["id"]),
                    title=plain(j.get("name")),
                    url=f"https://jobs.smartrecruiters.com/{board}/{quote(str(j['id']))}",
                    location=location,
                    posted_at=posted,
                    department=_first(
                        plain((j.get("department") or {}).get("label")),
                        plain((j.get("function") or {}).get("label")),
                    ),
                    employment_type=plain((j.get("typeOfEmployment") or {}).get("label")) or None,
                    detail_ref=str(j["id"]),
                    raw=j,
                )
            )
        offset += len(items)
        if not items or offset >= total:
            break
    postings, complete = _newest(found, window, complete=total is not None and offset >= total)
    return Fetched(postings, http.requests, complete, {"region_total": total})


async def smartrecruiters_detail(company: Company, http: PoliteClient, ref: str) -> Detail:
    data = await http.json(
        "GET", f"{SMARTRECRUITERS_API}/{quote(company.board or '')}/postings/{quote(ref)}"
    )
    sections = (data.get("jobAd") or {}).get("sections") or {}
    parts = []
    for key in ("jobDescription", "qualifications", "additionalInformation", "companyDescription"):
        section = sections.get(key) or {}
        text = html_to_text(section.get("text"))
        if text:
            title = plain(section.get("title"))
            parts.append(f"{title}\n{text}" if title else text)
    return Detail("\n\n".join(parts), data, url=http_url(data.get("postingUrl")))


# ------------------------------------------------------------------ Workday


def _workday_base(company: Company) -> str:
    return f"https://{company.tenant}.{company.pod}.myworkdayjobs.com"


def _workday_api(company: Company) -> str:
    return f"{_workday_base(company)}/wday/cxs/{company.tenant}/{company.site}"


_N_LOCATIONS = re.compile(r"^\d+\s+locations?$", re.I)


def workday_location(locations_text: str | None, path: str) -> str:
    """The list's location, or when it says nothing ("" or "2 Locations") the primary one
    every Workday link names: /job/<Mumbai-Goregaon>/<title>_<id> -> "Mumbai Goregaon".
    The opening's own page gives every location once read."""
    text = plain(locations_text)
    if text and not _N_LOCATIONS.match(text):
        return text
    parts = path.split("/")
    from_path = parts[2].replace("-", " ").strip() if len(parts) > 3 else ""
    return from_path or text


def workday_region_facet(facets: list[dict[str, Any]], region: Region) -> dict[str, list[str]]:
    """The list filter for the region. A country facet value named exactly like the
    region wins; otherwise every location value naming the country or one of its places
    ("India, Bangalore", "Gurugram, DLF Downtown"), in the location facet with most."""
    exact: dict[str, list[str]] = {}
    places: dict[str, list[str]] = {}
    pattern = region.pattern()

    def walk(param: str | None, node: dict[str, Any]) -> None:
        own = node.get("facetParameter") or param
        for value in node.get("values") or []:
            descriptor = str(value.get("descriptor") or "")
            if own and "id" in value:
                if descriptor.strip().lower() == region.name.lower() and not exact:
                    exact[own] = [value["id"]]
                elif "location" in own.lower() and pattern.search(descriptor):
                    places.setdefault(own, []).append(value["id"])
            walk(own, value)

    for facet in facets:
        walk(facet.get("facetParameter"), facet)
    if exact:
        return exact
    if places:
        param = max(places, key=lambda p: len(places[p]))
        return {param: places[param]}
    return {}


async def workday(company: Company, http: PoliteClient, window: Window) -> Fetched:
    api = f"{_workday_api(company)}/jobs"
    first = await http.json(
        "POST", api, json={"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""}
    )
    facet = workday_region_facet(first.get("facets") or [], window.region)
    if not facet:
        raise SourceError("no_region_filter", f"no {window.region.name} location filter")
    found: list[Posting] = []
    offset, complete, total = 0, False, 0
    base = _workday_base(company)
    max_pages = company.max_pages or WORKDAY_MAX_PAGES
    for page in range(max_pages):
        data = await http.json(
            "POST",
            api,
            json={
                "appliedFacets": facet,
                "limit": WORKDAY_PAGE,
                "offset": offset,
                "searchText": "",
            },
        )
        items = data.get("jobPostings") or []
        if page == 0:
            total = int(data.get("total") or 0)  # only the first page carries it
        for j in items:
            path = j.get("externalPath") or ""
            posted = parse_workday_posted(j.get("postedOn"), window.now)
            if not path.startswith("/") or posted is None or posted < window.since:
                continue
            bullets = j.get("bulletFields") or []
            found.append(
                Posting(
                    external_id=str(bullets[0]) if bullets else path,
                    title=plain(j.get("title")),
                    url=f"{base}/{company.site}{path}",
                    location=workday_location(j.get("locationsText"), path),
                    posted_at=posted,
                    detail_ref=path,
                    raw=j,
                )
            )
        offset += len(items)
        # Not every site lists newest first (Accenture mixes ages on every page), so the
        # walk can't stop at the first old page: it reads up to max_pages and filters.
        if len(items) < WORKDAY_PAGE or (total and offset >= total):
            complete = True
            break
        if page + 1 >= max_pages:
            break
    postings, complete = _newest(found, window, complete=complete)
    notes = {"region_filter": next(iter(facet)), "region_total": total, "read": offset}
    return Fetched(postings, http.requests, complete, notes)


async def workday_detail(company: Company, http: PoliteClient, ref: str) -> Detail:
    data = await http.json("GET", f"{_workday_api(company)}{ref}")
    info = data.get("jobPostingInfo") or {}
    locations = [plain(info.get("location"))] + [
        plain(x) for x in info.get("additionalLocations") or []
    ]
    return Detail(
        html_to_text(info.get("jobDescription")),
        data,
        location=", ".join(x for x in locations if x) or None,
        url=http_url(info.get("externalUrl")),
        posted_at=parse_iso(info.get("startDate")),
        closes_at=parse_closing(info.get("endDate")),
        employment_type=plain(info.get("timeType")) or None,
    )


# ------------------------------------------------------------------ Oracle Recruiting Cloud


def _oracle_url(company: Company, finder: str, expand: str) -> str:
    # The finder's ; , = are part of Oracle's syntax and must stay unencoded.
    return (
        f"https://{company.host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
        f"?onlyData=true&expand={expand}&finder={finder}"
    )


async def oracle(company: Company, http: PoliteClient, window: Window) -> Fetched:
    site = company.site
    facets = await http.json(
        "GET",
        _oracle_url(
            company,
            f"findReqs;siteNumber={site},facetsList=LOCATIONS,limit=1,offset=0",
            "requisitionList,locationsFacet",
        ),
    )
    item = (facets.get("items") or [{}])[0]
    region_id = next(
        (
            f.get("Id")
            for f in item.get("locationsFacet") or []
            if str(f.get("Name") or "").strip().lower() == window.region.name.lower()
        ),
        None,
    )
    if region_id is None:
        raise SourceError("no_region_filter", f"no {window.region.name} location filter")
    found: list[Posting] = []
    offset, complete = 0, False
    for _ in range(MAX_PAGES):
        data = await http.json(
            "GET",
            _oracle_url(
                company,
                f"findReqs;siteNumber={site},limit=25,offset={offset},"
                f"sortBy=POSTING_DATES_DESC,selectedLocationsFacet={region_id}",
                "requisitionList",
            ),
        )
        page = ((data.get("items") or [{}])[0]).get("requisitionList") or []
        in_window = 0
        for r in page:
            posted = parse_iso(r.get("PostedDate"))
            if posted is None or not r.get("Id") or posted < window.since:
                continue
            in_window += 1
            req_id = str(r["Id"])
            found.append(
                Posting(
                    external_id=req_id,
                    title=plain(r.get("Title")),
                    url=f"https://{company.host}/hcmUI/CandidateExperience/en/sites/{site}/job/{req_id}",
                    location=plain(r.get("PrimaryLocation")),
                    posted_at=posted,
                    department=plain(r.get("JobFamily")) or None,
                    detail_ref=req_id,
                    raw=r,
                )
            )
        offset += len(page)
        # Sorted newest first, but loosely: only a page with nothing in the window ends it.
        if len(page) < 25 or in_window == 0:
            complete = True
            break
        if len(found) >= window.cap:
            break
    postings, complete = _newest(found, window, complete=complete)
    return Fetched(postings, http.requests, complete)


async def oracle_detail(company: Company, http: PoliteClient, ref: str) -> Detail:
    url = (
        f"https://{company.host}/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
        f'?expand=all&onlyData=true&finder=ById;Id="{quote(ref)}",siteNumber={company.site}'
    )
    data = await http.json("GET", url)
    item = (data.get("items") or [{}])[0]
    parts = [
        html_to_text(item.get(k))
        for k in (
            "ExternalDescriptionStr",
            "ExternalResponsibilitiesStr",
            "ExternalQualificationsStr",
        )
    ]
    return Detail(
        "\n\n".join(p for p in parts if p),
        data,
        posted_at=parse_iso(item.get("ExternalPostedStartDate")),
        closes_at=parse_closing(item.get("ExternalPostedEndDate")),
        employment_type=plain(item.get("JobSchedule")) or None,
    )


# ------------------------------------------------------------------ amazon.jobs


async def amazon(company: Company, http: PoliteClient, window: Window) -> Fetched:
    found: list[Posting] = []
    offset, complete = 0, False
    for _ in range(MAX_PAGES):
        data = await http.json(
            "GET",
            "https://www.amazon.jobs/en/search.json",
            params={
                "normalized_country_code[]": window.region.iso3,
                "result_limit": 100,
                "offset": offset,
                "sort": "recent",
            },
        )
        jobs = data.get("jobs") or []
        in_window = 0
        for j in jobs:
            posted = parse_long_date(j.get("posted_date"))
            path = j.get("job_path") or ""
            if posted is None or not path.startswith("/") or posted < window.since:
                continue
            in_window += 1
            sections = [
                html_to_text(j.get("description")),
                "Basic qualifications\n" + html_to_text(j.get("basic_qualifications"))
                if j.get("basic_qualifications")
                else "",
                "Preferred qualifications\n" + html_to_text(j.get("preferred_qualifications"))
                if j.get("preferred_qualifications")
                else "",
            ]
            found.append(
                Posting(
                    external_id=str(j.get("id_icims") or j.get("id") or path),
                    title=plain(j.get("title")),
                    url=f"https://www.amazon.jobs{path}",
                    location=plain(j.get("normalized_location") or j.get("location")),
                    posted_at=posted,
                    department=plain(j.get("job_category")) or None,
                    description="\n\n".join(s for s in sections if s),
                    raw=j,
                )
            )
        offset += len(jobs)
        # "recent" is only roughly by date: only a page with nothing in the window ends it.
        if len(jobs) < 100 or in_window == 0:
            complete = True
            break
        if len(found) >= window.cap:
            break
    postings, complete = _newest(found, window, complete=complete)
    return Fetched(postings, http.requests, complete, {"region_total": data.get("hits")})


# ------------------------------------------------------------------ SuccessFactors (RSS)

_TRAILING_PLACE = re.compile(r"^(.*\S)\s*\(([^()]*)\)\s*$")
_LAST_NUMBER = re.compile(r"/(\d{4,})/?$")


def parse_successfactors_rss(
    xml_text: str,
) -> list[tuple[str, str, str, str, datetime | None, str, dict[str, Any]]]:
    """(id, title, location, url, published, description, raw) per <item>. The location
    is the title's trailing "(Mumbai, MH, IN, 400028)"; raw is every field of the item."""
    root = ET.fromstring(xml_text)  # noqa: S314 - stdlib parser; no DTD / entity expansion used
    out = []
    for item in root.iter("item"):
        link = http_url(item.findtext("link"))
        if not link:
            continue
        parts = urlsplit(link)
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
        match = _LAST_NUMBER.search(parts.path)
        raw_title = plain(item.findtext("title"))
        place = _TRAILING_PLACE.match(raw_title)
        title, location = (place.group(1), place.group(2)) if place else (raw_title, "")
        out.append(
            (
                match.group(1) if match else parts.path,
                title,
                location,
                url,
                parse_rfc822(item.findtext("pubDate")),
                html_to_text(item.findtext("description")),
                {child.tag: child.text for child in item},
            )
        )
    return out


async def successfactors(company: Company, http: PoliteClient, window: Window) -> Fetched:
    found: list[Posting] = []
    for keyword in company.keywords or ("",):
        xml_text = await http.text(
            f"https://{company.host}/services/rss/job/",
            params={"locale": "en_US", "keywords": keyword},
        )
        try:
            items = parse_successfactors_rss(xml_text)
        except ET.ParseError as error:
            raise SourceError("bad_response", "not RSS") from error
        for ext_id, title, location, url, published, description, raw in items:
            if published is None or not (company.assume_region or window.in_region(location)):
                continue
            found.append(
                Posting(
                    external_id=ext_id,
                    title=title,
                    url=url,
                    location=location,
                    posted_at=published,
                    description=description,
                    detail_ref=url,
                    raw=raw,
                )
            )
    # A feed shows only its newest items: never a complete view.
    postings, _ = _newest(found, window, complete=False)
    return Fetched(postings, http.requests, False)


_META = re.compile(
    r"""<meta\s+itemprop=["']([A-Za-z]+)["']\s+content=["']([^"']*)["']""", re.IGNORECASE
)


def parse_successfactors_page(html: str) -> dict[str, str]:
    """The schema.org JobPosting fields the job page carries as <meta itemprop=...>:
    datePosted, validThrough, addressLocality, postalCode, hiringOrganization, ..."""
    return {name: value for name, value in _META.findall(html)}


async def successfactors_detail(company: Company, http: PoliteClient, ref: str) -> Detail:
    """The job page (the feed already gave the description): exact dates, address."""
    url = http_url(ref)
    if not url or urlsplit(url).netloc != company.host:
        raise SourceError("bad_response", "job page is not on the company's site")
    res = await http.request("GET", url, accept="text/html")
    meta = parse_successfactors_page(res.text)
    return Detail(
        "",
        meta,
        posted_at=parse_successfactors_date(meta.get("datePosted")),
        closes_at=parse_successfactors_date(meta.get("validThrough")),
    )


# ------------------------------------------------------------------ dispatch

Lister = Callable[[Company, PoliteClient, Window], Awaitable[Fetched]]
DetailFetcher = Callable[[Company, PoliteClient, str], Awaitable[Detail]]

LISTERS: dict[str, Lister] = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "workday": workday,
    "oracle": oracle,
    "amazon": amazon,
    "successfactors": successfactors,
}
DETAILS: dict[str, DetailFetcher] = {
    "smartrecruiters": smartrecruiters_detail,
    "workday": workday_detail,
    "oracle": oracle_detail,
    "successfactors": successfactors_detail,
}


async def fetch(company: Company, http: PoliteClient, window: Window) -> Fetched:
    window = replace(window, cap=company.max_openings or window.cap)
    return await LISTERS[company.source](company, http, window)


async def fetch_detail(company: Company, http: PoliteClient, ref: str) -> Detail | None:
    fetcher = DETAILS.get(company.source)
    return await fetcher(company, http, ref) if fetcher else None
