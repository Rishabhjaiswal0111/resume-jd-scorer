"""Careers-page links and "paste a careers URL" detection. PURE.

`careers_page` is the page a person would open to browse a company's openings (shown in
the companies list). `detect` turns a careers URL an admin pastes into the source and
identifiers the connectors need; `Test` then proves it against the live site.
"""

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from app.openings.config import Company


def careers_page(company: Company) -> str:
    match company.source:
        case "greenhouse":
            return f"https://job-boards.greenhouse.io/{company.board}"
        case "lever":
            eu = company.host and ".eu." in company.host
            return f"https://jobs{'.eu' if eu else ''}.lever.co/{company.board}"
        case "ashby":
            return f"https://jobs.ashbyhq.com/{company.board}"
        case "smartrecruiters":
            return f"https://careers.smartrecruiters.com/{company.board}"
        case "workday":
            return f"https://{company.tenant}.{company.pod}.myworkdayjobs.com/{company.site}"
        case "oracle":
            return f"https://{company.host}/hcmUI/CandidateExperience/en/sites/{company.site}/jobs"
        case "amazon":
            return "https://www.amazon.jobs/en/search?country=IND"
        case "successfactors":
            return f"https://{company.host}/"
        case _:  # jsearch: no single page
            return ""


@dataclass(frozen=True)
class Detected:
    source: str
    settings: dict[str, Any] = field(default_factory=dict)
    note: str = ""


_WORKDAY = re.compile(r"^(?P<tenant>[a-z0-9-]+)\.(?P<pod>wd\d+)\.myworkdayjobs\.com$", re.I)
_ORACLE_SITE = re.compile(r"/sites/(?P<site>[A-Za-z0-9_]+)")


def _first_segment(path: str, skip: tuple[str, ...] = ()) -> str | None:
    parts = [p for p in path.split("/") if p and p not in skip]
    return parts[0] if parts else None


def detect(url: str) -> Detected | None:
    """The source and identifiers for a careers URL, or None when it isn't one of the
    systems we read. SuccessFactors sites run on the company's own domain, so any other
    https URL is offered as SuccessFactors for the admin to Test."""
    raw = url.strip()
    if not raw.startswith(("http://", "https://")):
        raw = f"https://{raw}"
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    path = parts.path
    if not host or "." not in host:
        return None
    if host in ("job-boards.greenhouse.io", "boards.greenhouse.io", "boards-api.greenhouse.io"):
        board = _first_segment(path, ("v1", "boards", "embed", "job_board"))
        return Detected("greenhouse", {"board": board}) if board else None
    if host in ("jobs.lever.co", "jobs.eu.lever.co"):
        board = _first_segment(path)
        if not board:
            return None
        settings: dict[str, Any] = {"board": board}
        if host == "jobs.eu.lever.co":
            settings["host"] = "api.eu.lever.co"
        return Detected("lever", settings)
    if host == "jobs.ashbyhq.com":
        board = _first_segment(path)
        return Detected("ashby", {"board": board}) if board else None
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
        board = _first_segment(path)
        return Detected("smartrecruiters", {"board": board}) if board else None
    workday = _WORKDAY.match(host)
    if workday:
        site = _first_segment(path, ("en-US", "en-GB", "en"))
        if not site or site in ("wday", "job"):
            return None
        return Detected(
            "workday",
            {"tenant": workday["tenant"].lower(), "pod": workday["pod"].lower(), "site": site},
        )
    if host.endswith(".oraclecloud.com"):
        found = _ORACLE_SITE.search(path)
        return Detected("oracle", {"host": host, "site": found["site"]}) if found else None
    if host.endswith("amazon.jobs"):
        return Detected("amazon")
    return Detected(
        "successfactors",
        {"host": host, "keywords": ["India"]},
        note="Not a known system: tried as a SuccessFactors careers site. Test it before saving.",
    )


def company_settings(company: Company) -> dict[str, Any]:
    """The source-specific part of a company, as stored in opening_companies.settings."""
    data = company.model_dump(exclude={"key", "name", "sector", "source", "enabled"})
    return {k: v for k, v in data.items() if v not in (None, False)}
