"""Global search: job-board openings through JSearch (OpenWeb Ninja), which reads Google
for Jobs and so sees LinkedIn, Naukri, Indeed, foundit, ... (docs/adr/0017).

Only shaping lives here: the search parameters and turning an answer into Postings. The
calls themselves (credit budget, cache, ledger) are in app/services/jsearch_service.py.

API facts (search-v2 OpenAPI spec, read 2026-12-03, and a real answer in
tests/fixtures/jsearch/):
- GET {base}/search-v2, key in the `x-api-key` header.
- One page = up to 10 jobs = one credit; the next page is asked for with `cursor` (the
  previous answer's data.cursor). The answer's `x-rapidapi-billing` header says what was
  charged ("Queries=1; Requests=1").
- `job_id` is ~800 characters and opaque; `job_uid` (Google's docid) is short and stable.
- Dates are often whole days (midnight UTC); `job_city` is missing on ~40 % of jobs,
  `job_location` on ~10 %; `job_employment_type` uses an en dash ("Full-time" with U+2013), so the
  `job_employment_types` codes are used instead.
"""

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any

from app.openings.config import Company, Region
from app.openings.sources import Posting
from app.openings.text import http_url, parse_iso, plain

PAGE_SIZE = 10  # jobs per page (= per credit)
# What people see instead of the vendor's name (the feature is "Global search" in code,
# "Open Search" on screen since 2026-12-07; migration 0023 renamed stored rows).
SECTOR = "Open Search"

# The default searches, chosen by real calls on 2026-12-04 (ADR-0017, "Search wording"):
# role titles that MBA and engineering graduates are hired under, each of which filled
# its page (10 jobs a credit) with relevant jobs. "fresher jobs in India" brought mostly
# sales / data-entry posts; narrow phrases ("campus hiring 2026", "B.Tech fresher jobs"),
# OR, "via linkedin" and JSearch's experience filter brought 0-3 jobs a credit.
# "in India" is left out: country=in already limits to India, and the suffix shrank pages.
DEFAULT_QUERIES = (
    "graduate engineer trainee",
    "software engineer fresher",
    "management trainee",
    "entry level analyst",
)
# Every 3 days, asking for the last 3 days: no gaps, little overlap (see _date_posted).
EVERY_HOURS = 72

_TYPES = {
    "FULLTIME": "Full time",
    "PARTTIME": "Part time",
    "INTERN": "Internship",
    "CONTRACTOR": "Contract",
}
# "ACME PRIVATE LIMITED (ACME PRIVATE LIMITED)" -> "ACME PRIVATE LIMITED"
_REPEATED = re.compile(r"^(?P<name>.+?)\s*\((?P=name)\)$", re.I)
_BILLING = re.compile(r"Requests\s*=\s*(\d+)", re.I)
# Boards that hide the employer put a placeholder in its place (seen 2026-12-04, mostly
# Jobrapido): "Recognized", "Leading", "Nameless", "Important Group", "Confidential
# company". Such a job can't be listed under a company, so it is left out.
_PLACEHOLDER = re.compile(
    r"^(recognized|leading|nameless|confidential( company)?"
    r"|important (group|business|company\b.*))$",
    re.I,
)


def search_params(company: Company, query: str, date_posted: str, region: Region) -> dict[str, str]:
    """One page of one query. `date_posted`: today | 3days | week | month."""
    params = {
        "query": query,
        "country": region.iso2.lower(),
        "date_posted": date_posted,
        "num_pages": "1",  # one page per call, so paging can stop as soon as it's enough
    }
    return params


def cache_key(params: dict[str, str], page: int) -> str:
    """The same search, whatever the date window (a page fetched recently with a wider
    window holds what a narrower one would): what a cached answer is looked up by."""
    same = {k: v for k, v in params.items() if k not in ("date_posted", "cursor")}
    blob = json.dumps({"page": page, **same}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:40]


def credits_charged(header: str | None) -> int:
    """From `x-rapidapi-billing: Queries=1; Requests=1`; 1 when it's not said."""
    found = _BILLING.search(header or "")
    return int(found.group(1)) if found else 1


def employer(name: str | None) -> str:
    """The employer's name; "" for a placeholder, which isn't one."""
    text = plain(name, 120)
    repeated = _REPEATED.match(text)
    text = repeated.group("name") if repeated else text
    return "" if _PLACEHOLDER.match(text) else text


def _url(j: dict[str, Any]) -> str | None:
    """The employer's own page when Google lists one, else the job board's."""
    for option in j.get("apply_options") or []:
        if option.get("is_direct") and http_url(option.get("apply_link")):
            return http_url(option.get("apply_link"))
    return http_url(j.get("job_apply_link"))


def _location(j: dict[str, Any], region: Region) -> str:
    if j.get("job_is_remote"):
        return "Remote"
    place = plain(j.get("job_location")) or ", ".join(
        p for p in (plain(j.get("job_city")), plain(j.get("job_state"))) if p
    )
    if (j.get("job_country") or "").upper() == region.iso2.upper() or not j.get("job_country"):
        return f"{place}, {region.name}" if place else region.name
    return ", ".join(p for p in (place, plain(j.get("job_country"))) if p)


def _posted(j: dict[str, Any]) -> datetime | None:
    found = parse_iso(j.get("job_posted_at_datetime_utc"))
    if found is None and isinstance(j.get("job_posted_at_timestamp"), int | float):
        found = datetime.fromtimestamp(j["job_posted_at_timestamp"], tz=UTC)
    return found


def _type(j: dict[str, Any]) -> str | None:
    for code in j.get("job_employment_types") or []:
        if code in _TYPES:
            return _TYPES[code]
    return plain(j.get("job_employment_type")) or None


def external_id(j: dict[str, Any]) -> str | None:
    uid = j.get("job_uid")
    if isinstance(uid, str) and uid:
        return uid[:64]
    job_id = j.get("job_id")
    if isinstance(job_id, str) and job_id:
        return "id:" + hashlib.sha256(job_id.encode()).hexdigest()[:40]
    return None


def words(text: str | None) -> str:
    """Lower-case words only: "GET (Graduate Engineer Trainee)" -> "get graduate engineer
    trainee". What decides that two titles are the same job."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())


def dated(j: dict[str, Any]) -> bool:
    return _posted(j) is not None


def parse(data: Any, region: Region, answered_at: datetime) -> tuple[list[Posting], str | None]:
    """Postings in one answer (ones outside the region, or with no link, id or real
    employer, are left out), and the cursor for the next page (None = no more).

    A job with no posted date gets `answered_at`, when the answer was fetched. On
    2026-12-04, 185 of 195 Indian jobs (38 of 39 answers) came without one, against 10 of
    10 the day before; the search's own `date_posted` window still bounds their age."""
    body = data.get("data") if isinstance(data, dict) else None
    if not isinstance(body, dict) or not isinstance(body.get("jobs"), list):
        raise ValueError("expected data.jobs")
    found: list[Posting] = []
    for j in body["jobs"]:
        if not isinstance(j, dict):
            continue
        country = (j.get("job_country") or "").upper()
        if country and country != region.iso2.upper():
            continue
        jid, url, posted = external_id(j), _url(j), _posted(j) or answered_at
        name = employer(j.get("employer_name"))
        if not (jid and url and posted and name):
            continue
        found.append(
            Posting(
                external_id=jid,
                title=plain(j.get("job_title")),
                url=url,
                location=_location(j, region),
                posted_at=posted,
                employment_type=_type(j),
                description=(j.get("job_description") or "").strip() or None,
                raw=j,
                employer=name,
                publisher=plain(j.get("job_publisher"), 80) or None,
            )
        )
    cursor = body.get("cursor")
    return found, cursor if isinstance(cursor, str) and cursor else None
