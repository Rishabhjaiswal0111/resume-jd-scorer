"""The openings config files (companies.toml, roles.toml), loaded and checked once.

A mistake in either file (unknown source, a Workday company without a site, a pattern
that isn't a valid regex, two companies with the same key) fails loudly at load time
with the file and the company / family named, instead of silently gathering nothing.
"""

import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

HERE = Path(__file__).resolve().parent
DEFAULT_COMPANIES_FILE = HERE / "companies.toml"
DEFAULT_ROLES_FILE = HERE / "roles.toml"

Source = Literal[
    "greenhouse",
    "lever",
    "ashby",
    "smartrecruiters",
    "workday",
    "oracle",
    "amazon",
    "successfactors",
    "jsearch",  # Global search: job boards through Google for Jobs (paid, docs/adr/0017)
]
SOURCES: tuple[str, ...] = Source.__args__  # type: ignore[attr-defined]

# What each source needs besides key / name / sector.
_REQUIRED: dict[str, tuple[str, ...]] = {
    "greenhouse": ("board",),
    "lever": ("board",),
    "ashby": ("board",),
    "smartrecruiters": ("board",),
    "workday": ("tenant", "pod", "site"),
    "oracle": ("host", "site"),
    "amazon": (),
    "successfactors": ("host", "keywords"),
    "jsearch": ("queries",),
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class City(_Strict):
    name: str  # what people see and filter by
    state: str
    aliases: tuple[str, ...] = ()  # other spellings found in locations


class Region(_Strict):
    name: str
    iso2: str = Field(min_length=2, max_length=2)
    iso3: str = Field(min_length=3, max_length=3)
    city: tuple[City, ...] = ()

    @model_validator(mode="after")
    def _unique_names(self) -> "Region":
        seen: set[str] = set()
        for c in self.city:
            for n in (c.name, *c.aliases):
                if n.lower() in seen:
                    raise ValueError(f"city name or alias {n!r} is listed twice")
                seen.add(n.lower())
        return self

    @property
    def places(self) -> tuple[str, ...]:
        """Every city name and alias."""
        return tuple(n for c in self.city for n in (c.name, *c.aliases))

    def pattern(self) -> re.Pattern[str]:
        """Matches a location string in this region: the country, a listed city, or the
        ISO code as the last part, as SuccessFactors writes it ("Bengaluru, IN", "Mumbai,
        MH, IN, 400028" with a 6-digit PIN). "Indianapolis, IN, US" is not a match."""
        names = "|".join(re.escape(p) for p in (self.name, *self.places))
        code = re.escape(self.iso2)
        return re.compile(rf"\b(?:{names})\b|(?:^|,)\s*{code}(?:\s*,\s*\d{{6}})?\s*$", re.I)


class Company(_Strict):
    key: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    sector: str
    source: Source
    enabled: bool = True
    board: str | None = None
    tenant: str | None = None
    pod: str | None = Field(default=None, pattern=r"^wd\d+$")
    site: str | None = None
    host: str | None = Field(default=None, pattern=r"^[a-z0-9.-]+$")
    keywords: tuple[str, ...] | None = None
    max_openings: int | None = Field(default=None, ge=1, le=1000)
    max_pages: int | None = Field(default=None, ge=1, le=50)  # Workday list pages to read
    # Every opening is in the region (an Indian employer whose feed omits the country).
    assume_region: bool = False
    # jsearch: each query is one search; each page of it costs one credit (10 jobs).
    queries: tuple[str, ...] | None = None
    pages_per_query: int | None = Field(default=None, ge=1, le=5)
    every_hours: int | None = Field(default=None, ge=6, le=24 * 14)  # how often it runs

    @model_validator(mode="after")
    def _has_what_its_source_needs(self) -> "Company":
        missing = [f for f in _REQUIRED[self.source] if getattr(self, f) in (None, "", ())]
        if missing:
            raise ValueError(f"{self.key}: source {self.source} needs {', '.join(missing)}")
        if self.queries is not None:
            cleaned = [q for q in self.queries if q.strip()]
            if len(cleaned) != len(self.queries) or len(cleaned) > 20:
                raise ValueError("queries: 1 to 20, none empty")
            if any(len(q) > 200 for q in cleaned):
                raise ValueError("queries: at most 200 characters each")
        return self


class CompaniesFile(_Strict):
    region: Region
    company: tuple[Company, ...]

    @model_validator(mode="after")
    def _unique_keys(self) -> "CompaniesFile":
        seen: set[str] = set()
        for c in self.company:
            if c.key in seen:
                raise ValueError(f"company key {c.key!r} is used twice")
            seen.add(c.key)
        return self

    @property
    def enabled(self) -> tuple[Company, ...]:
        return tuple(c for c in self.company if c.enabled)

    def get(self, key: str) -> Company | None:
        return next((c for c in self.company if c.key == key), None)


def _check_patterns(owner: str, patterns: tuple[str, ...]) -> tuple[str, ...]:
    for p in patterns:
        try:
            re.compile(p)
        except re.error as error:
            raise ValueError(f"{owner}: bad pattern {p!r}: {error}") from error
    return patterns


class Family(_Strict):
    key: str = Field(pattern=r"^[a-z_]+$")
    label: str
    tracks: tuple[str, ...] = ()
    patterns: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _valid(self) -> "Family":
        _check_patterns(f"family {self.key}", self.patterns)
        return self


class Level(_Strict):
    key: str = Field(pattern=r"^[a-z_]+$")
    label: str
    patterns: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _valid(self) -> "Level":
        _check_patterns(f"seniority {self.key}", self.patterns)
        return self


class MbaRule(_Strict):
    patterns: tuple[str, ...]

    @model_validator(mode="after")
    def _valid(self) -> "MbaRule":
        _check_patterns("mba", self.patterns)
        return self


class RolesFile(_Strict):
    tracks: dict[str, str]
    family: tuple[Family, ...]
    other: Family
    seniority: tuple[Level, ...] = Field(min_length=1)
    mba: MbaRule

    @model_validator(mode="after")
    def _known_tracks(self) -> "RolesFile":
        for f in (*self.family, self.other):
            unknown = set(f.tracks) - set(self.tracks)
            if unknown:
                raise ValueError(f"family {f.key}: unknown tracks {sorted(unknown)}")
        keys = [f.key for f in (*self.family, self.other)]
        if len(keys) != len(set(keys)):
            raise ValueError("family keys must be unique")
        return self

    def family_by_key(self, key: str) -> Family:
        return next((f for f in self.family if f.key == key), self.other)

    def level_by_key(self, key: str) -> Level:
        return next((s for s in self.seniority if s.key == key), self.seniority[-1])


@dataclass(frozen=True)
class OpeningsConfig:
    companies: CompaniesFile
    roles: RolesFile


def _read(path: Path) -> dict[str, object]:
    with path.open("rb") as f:
        return tomllib.load(f)


def load(companies_file: Path | None = None, roles_file: Path | None = None) -> OpeningsConfig:
    companies_path = companies_file or DEFAULT_COMPANIES_FILE
    roles_path = roles_file or DEFAULT_ROLES_FILE
    try:
        companies = CompaniesFile.model_validate(_read(companies_path))
    except ValueError as error:
        raise ValueError(f"{companies_path}: {error}") from error
    try:
        roles = RolesFile.model_validate(_read(roles_path))
    except ValueError as error:
        raise ValueError(f"{roles_path}: {error}") from error
    return OpeningsConfig(companies, roles)


def current(companies_file: Path | None = None, roles_file: Path | None = None) -> OpeningsConfig:
    """The config as the files are now: re-read only when a file changed (mtime), so an
    edit applies without a restart and a request doesn't parse TOML each time."""
    companies_path = companies_file or DEFAULT_COMPANIES_FILE
    roles_path = roles_file or DEFAULT_ROLES_FILE
    return _load_at(
        companies_path, companies_path.stat().st_mtime_ns, roles_path, roles_path.stat().st_mtime_ns
    )


@lru_cache(maxsize=4)
def _load_at(companies: Path, _c_mtime: int, roles: Path, _r_mtime: int) -> OpeningsConfig:
    return load(companies, roles)
