"""One format for what careers sites write many ways (docs/adr/0014).

Sites write the same city as "bangalore, India", "IN - Bengaluru, India" and
"IND-Bangalore-TowerE,RMZ Infin", and the same job type as "Full-time", "FullTime" and
"On-roll". Every stored opening goes through here, so lists, filters and the candidate
page show one form. The site's own text is kept beside it (Opening.location_raw, raw),
so a better rule or a new city in companies.toml re-derives everything
(`make openings-rederive`) without reading a site again.

Pure functions: no I/O, no database.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

from app.openings.config import Region

MAX_CITIES_SHOWN = 3


@dataclass(frozen=True)
class Place:
    display: str  # "Bengaluru", "Bengaluru, Pune", "Remote", or the site's text, tidied
    cities: tuple[str, ...]  # canonical city names, in the order the site gave them
    remote: bool


@lru_cache(maxsize=8)
def _city_matcher(region: Region) -> tuple[re.Pattern[str], dict[str, str]]:
    """One pattern for every name and alias, longest first, so "Navi Mumbai" is one city
    and not also Mumbai; and a lookup from any spelling to the city's name."""
    lookup = {n.lower(): c.name for c in region.city for n in (c.name, *c.aliases)}
    names = sorted(lookup, key=len, reverse=True)
    if not names:
        return re.compile(r"(?!x)x"), lookup
    alternatives = "|".join(re.escape(n) for n in names)
    # "Hosur Road, Bangalore" is a street in Bengaluru, not the town of Hosur.
    street = r"(?!\s+(?:road|rd)\b)"
    return re.compile(rf"(?<![a-z])(?:{alternatives})(?![a-z]){street}", re.I), lookup


_REMOTE = re.compile(r"\b(?:remote|work from home|wfh)\b", re.I)
_PIN = re.compile(r"\b\d{6}\b")
_N_LOCATIONS = re.compile(r"^\s*\d+\s+locations?\s*$", re.I)
_DASHES = "-\u2013"  # hyphen, en dash
# Between parts of a location: , ; | / > or a dash with spaces around it (or at an end).
_SEPARATORS = re.compile(rf"\s*(?:[,;|/>]|\s[{_DASHES}]\s|^[{_DASHES}]|[{_DASHES}]$)\s*")


def _part_case(part: str) -> str:
    """Only text the site shouted or whispered changes ("KUMBALGODU" -> "Kumbalgodu");
    mixed case is kept as written."""
    if part.isupper() or part.islower():
        return " ".join(_word_case(w) for w in part.split())
    return part


def _word_case(word: str) -> str:
    """ "KUMBALGODU" -> "Kumbalgodu", "pune" -> "Pune"; short capitals stay ("DLF", "12B")."""
    if word.isupper() and len(word) <= 3:
        return word
    return word.capitalize() if word.isupper() or word.islower() else word


def _tidy(text: str, region: Region) -> str:
    """The site's text when no listed city is in it: without the country, state codes
    ("MH") and PINs, in one case style ("KUMBALGODU, IND" -> "Kumbalgodu"). Nothing left:
    the region's name, since every stored opening is in it."""
    if _N_LOCATIONS.match(text):
        return "Several locations"
    drop = {region.name.lower(), region.iso2.lower(), region.iso3.lower()}
    kept: list[str] = []
    for part in _SEPARATORS.split(_PIN.sub(" ", text)):
        part = " ".join((part or "").split())
        is_code = len(part) == 2 and part.isalpha() and part.isupper()
        if not part or is_code or part.lower() in drop:
            continue
        part = _part_case(part)
        if part.lower() not in (k.lower() for k in kept):
            kept.append(part)
    return ", ".join(kept) or region.name


def location(text: str | None, region: Region) -> Place:
    text = " ".join((text or "").split())
    pattern, lookup = _city_matcher(region)
    cities: list[str] = []
    for match in pattern.finditer(text):
        city = lookup[match.group(0).lower()]
        if city not in cities:
            cities.append(city)
    remote = bool(_REMOTE.search(text))
    if cities:
        shown = ", ".join(cities[:MAX_CITIES_SHOWN])
        more = len(cities) - MAX_CITIES_SHOWN
        display = f"{shown} +{more} more" if more > 0 else shown
        if remote:
            display += " or remote"
    elif remote:
        display = "Remote"
    else:
        display = _tidy(text, region)
    return Place(display=display[:300], cities=tuple(cities), remote=remote)


# Checked in order; the first that matches wins ("Intern - full time" is an internship).
_JOB_TYPES = (
    ("Internship", re.compile(r"\bintern(?:ship)?\b|\btrainee\s*ship\b", re.I)),
    ("Contract", re.compile(r"contract|temporary|\btemp\b|fixed[\s-]*term|freelance", re.I)),
    ("Part time", re.compile(r"part[\s_-]*time", re.I)),
    (
        "Full time",
        re.compile(r"full[\s_-]*time|permanent|regular|on[\s-]*roll|\bemployee\b", re.I),
    ),
)
JOB_TYPES = tuple(name for name, _ in _JOB_TYPES)


def job_type(text: str | None) -> str | None:
    """One of JOB_TYPES, or None when the site's words don't say (the words stay in raw)."""
    if not text:
        return None
    return next((name for name, pattern in _JOB_TYPES if pattern.search(text)), None)
