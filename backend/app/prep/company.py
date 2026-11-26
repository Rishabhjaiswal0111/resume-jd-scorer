"""Company profile for interview prep: Wikidata facts + a Wikipedia summary (no key).

Matching is "certain or nothing" (same rule as PII, ADR-0007). A wrong company shown to a
candidate is worse than none, so a Wikidata item is used only when:
- its label, enwiki title or the matched alias equals the JD's company name once legal
  suffixes are removed ("Infosys limited" == "Infosys", "Snowflake Inc." == "Snowflake"), and
- it carries company facts (industry, CEO, revenue, employees, stock exchange, legal form).
Live check (2026-11-24): Stripe, Salesforce, Snowflake (only via "Snowflake Inc"), Infosys
matched; the fictional demo "Pinecrest Schools" correctly did not (a Nigerian school of
that name has no company facts).

Every figure keeps its date ("as of 2019"): Wikidata values can be years old.

Wikimedia rate limits (mediawiki.org/wiki/Wikimedia_APIs/Rate_limits, 2026): 10 requests a
minute without identification, 200 with a User-Agent carrying contact info (a URL or an
email) -> WIKIMEDIA_CONTACT. Requests are spaced to stay inside the right limit, at most
one in flight, and a 429 is a note (respect Retry-After), never a crash.
Wikidata is CC0; the Wikipedia summary is CC BY-SA and is shown with a link to the article.
"""

import asyncio
import re
import time
import urllib.parse
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.prep.providers import ProviderError

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
MAX_WAIT_SECONDS = 15.0  # longest we wait in line for the rate limit before giving up
WIKIPEDIA_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/"

# Properties only companies have; at least one must be present (see module docstring).
COMPANY_PROPS = frozenset({"P452", "P414", "P1128", "P2139", "P169", "P1454", "P2226"})
P_INCEPTION, P_HQ, P_CEO, P_EMPLOYEES = "P571", "P159", "P169", "P1128"
P_REVENUE, P_NET_INCOME, P_INDUSTRY, P_WEBSITE, P_EXCHANGE = (
    "P2139",
    "P2295",
    "P452",
    "P856",
    "P414",
)
P_POINT_IN_TIME, P_TICKER = "P585", "P249"

CURRENCIES = {  # Wikidata unit item -> ISO code (others fall back to the unit's label)
    "Q4917": "USD",
    "Q4916": "EUR",
    "Q25224": "GBP",
    "Q80524": "INR",
    "Q8146": "JPY",
    "Q39099": "CNY",
    "Q259502": "AUD",
    "Q1104069": "CAD",
    "Q25344": "CHF",
    "Q122922": "SEK",
    "Q190951": "SGD",
}
_LEGAL = re.compile(
    r"\b(inc|incorporated|ltd|limited|llc|llp|plc|corp|corporation|co|company|gmbh|ag|sa|"
    r"pvt|private|pte|holdings|group|the)\b\.?",
    re.IGNORECASE,
)


def company_key(name: str) -> str:
    """'Snowflake Inc.' -> 'snowflake'; 'Infosys Limited' -> 'infosys'. Cache key + match."""
    text = _LEGAL.sub(" ", name.casefold().replace("&", " and "))
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


@dataclass
class Figure:
    amount: Decimal
    as_of: str | None  # "2024", "2017-03" or None when Wikidata gives no date
    currency: str | None = None


@dataclass
class CompanyFacts:
    wikidata_id: str
    label: str
    description: str | None = None
    enwiki_title: str | None = None
    website: str | None = None
    founded_year: int | None = None
    headquarters: str | None = None
    ceo: str | None = None
    industry: str | None = None
    employees: Figure | None = None
    revenue: Figure | None = None
    net_income: Figure | None = None
    exchange: str | None = None
    ticker: str | None = None
    summary: str | None = None  # Wikipedia lead, plain text
    wikipedia_url: str | None = None
    _refs: dict[str, str] = field(default_factory=dict)  # field -> item id awaiting a label


# ---------------------------------------------------------------------- parsing (pure)


def _time_text(value: dict[str, Any] | None) -> str | None:
    """Wikidata time -> '2024' / '2024-03' / '2024-03-05' by its precision."""
    if not value or not isinstance(value.get("time"), str):
        return None
    match = re.match(r"^\+?(-?\d{1,4})-(\d{2})-(\d{2})", value["time"])
    if not match:
        return None
    year, month, day = match.groups()
    precision = value.get("precision", 9)
    if precision >= 11 and day != "00":
        return f"{year}-{month}-{day}"
    if precision >= 10 and month != "00":
        return f"{year}-{month}"
    return year


def _best(claims: dict[str, Any], prop: str) -> dict[str, Any] | None:
    """The claim to show: preferred rank first, then the latest point in time."""
    best: tuple[tuple[bool, str], dict[str, Any]] | None = None
    for claim in claims.get(prop) or []:
        if claim.get("rank") == "deprecated" or "datavalue" not in claim.get("mainsnak", {}):
            continue
        when = ((claim.get("qualifiers") or {}).get(P_POINT_IN_TIME) or [{}])[0]
        stamp = (when.get("datavalue") or {}).get("value", {}).get("time", "")
        key = (claim.get("rank") == "preferred", stamp)
        if best is None or key > best[0]:
            best = (key, claim)
    return best[1] if best else None


def _value(claim: dict[str, Any] | None) -> Any:
    return claim["mainsnak"]["datavalue"]["value"] if claim else None


def _as_of(claim: dict[str, Any]) -> str | None:
    when = ((claim.get("qualifiers") or {}).get(P_POINT_IN_TIME) or [{}])[0]
    return _time_text((when.get("datavalue") or {}).get("value"))


def _figure(claim: dict[str, Any] | None) -> tuple[Figure, str | None] | None:
    """-> (figure, currency item id still to resolve, if any)."""
    value = _value(claim)
    if claim is None or not isinstance(value, dict):
        return None
    try:
        amount = Decimal(str(value.get("amount", "")).lstrip("+"))
    except InvalidOperation:
        return None
    unit = str(value.get("unit", "1")).rsplit("/", 1)[-1]
    currency = CURRENCIES.get(unit)
    pending = unit if unit.startswith("Q") and currency is None else None
    return Figure(amount=amount, as_of=_as_of(claim), currency=currency), pending


def pick_company(name: str, search: list[dict[str, Any]], entities: dict[str, Any]) -> str | None:
    """The first search hit (Wikidata's relevance order) that is certainly this company."""
    wanted = company_key(name)
    if not wanted:
        return None
    for hit in search:
        entity = entities.get(hit.get("id", ""))
        if not entity or not COMPANY_PROPS & set(entity.get("claims") or {}):
            continue
        names = [
            (entity.get("labels") or {}).get("en", {}).get("value", ""),
            (entity.get("sitelinks") or {}).get("enwiki", {}).get("title", ""),
            (hit.get("match") or {}).get("text", ""),
        ]
        if any(company_key(n) == wanted for n in names if n):
            return str(hit["id"])
    return None


def parse_entity(entity: dict[str, Any]) -> tuple[CompanyFacts, set[str]]:
    """Facts from one entity, plus the item ids whose labels are still needed."""
    claims = entity.get("claims") or {}
    facts = CompanyFacts(
        wikidata_id=entity["id"],
        label=(entity.get("labels") or {}).get("en", {}).get("value") or entity["id"],
        description=(entity.get("descriptions") or {}).get("en", {}).get("value"),
        enwiki_title=(entity.get("sitelinks") or {}).get("enwiki", {}).get("title"),
    )
    pending: set[str] = set()
    website = _value(_best(claims, P_WEBSITE))
    if isinstance(website, str) and website.startswith(("https://", "http://")):
        facts.website = website
    founded = _time_text(_value(_best(claims, P_INCEPTION)))
    if founded and founded.lstrip("-").split("-")[0].isdigit():
        facts.founded_year = int(founded.split("-")[0]) if not founded.startswith("-") else None
    for attr, prop in (
        ("headquarters", P_HQ),
        ("ceo", P_CEO),
        ("industry", P_INDUSTRY),
        ("exchange", P_EXCHANGE),
    ):
        claim = _best(claims, prop)
        item = (_value(claim) or {}).get("id") if claim else None
        if item:
            facts._refs[attr] = item
            pending.add(item)
        if prop == P_EXCHANGE and claim:
            ticker = ((claim.get("qualifiers") or {}).get(P_TICKER) or [{}])[0]
            symbol = (ticker.get("datavalue") or {}).get("value")
            facts.ticker = symbol if isinstance(symbol, str) else None
    for attr, prop in (("employees", P_EMPLOYEES), ("revenue", P_REVENUE)):
        parsed = _figure(_best(claims, prop))
        if parsed:
            figure, unit = parsed
            if attr == "employees":
                figure.currency = None
            elif unit:
                facts._refs[f"{attr}_currency"] = unit
                pending.add(unit)
            setattr(facts, attr, figure)
    parsed = _figure(_best(claims, P_NET_INCOME))
    if parsed:
        facts.net_income, unit = parsed
        if unit:
            facts._refs["net_income_currency"] = unit
            pending.add(unit)
    return facts, pending


def apply_labels(facts: CompanyFacts, labels: dict[str, Any]) -> CompanyFacts:
    def label(item: str) -> str | None:
        value = ((labels.get(item) or {}).get("labels") or {}).get("en", {}).get("value")
        return value if isinstance(value, str) else None

    for attr, item in facts._refs.items():
        name = label(item)
        if name is None:
            continue
        if attr.endswith("_currency"):
            figure = getattr(facts, attr.removesuffix("_currency"))
            if figure is not None:
                figure.currency = name
        else:
            setattr(facts, attr, name)
    facts._refs = {}
    return facts


# ---------------------------------------------------------------------- client


class Wikimedia:
    """Spaced, single-flight requests to Wikidata / Wikipedia (one limit covers both).

    Keep one instance per process (the worker's), so the spacing holds across jobs."""

    name = "wikimedia"

    def __init__(
        self, http: httpx.AsyncClient, contact: str | None, gap_seconds: float | None = None
    ) -> None:
        self._http = http
        self._agent = (
            f"jd-scorer-bot/0.1 ({contact}) httpx" if contact else "jd-scorer-bot/0.1 httpx"
        )
        # 200/min identified, 10/min not; keep a margin.
        self._gap = gap_seconds if gap_seconds is not None else (0.4 if contact else 6.5)
        self._lock = asyncio.Lock()
        self._next_at = 0.0
        self.requests = 0

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        async with self._lock:
            wait = self._next_at - time.monotonic()
            if wait > MAX_WAIT_SECONDS:
                # Still inside a long Retry-After: give up now (a note; the profile comes
                # on a later refresh) instead of blocking a worker for minutes.
                raise ProviderError("rate_limited", f"{round(wait)}s left")
            if wait > 0:
                await asyncio.sleep(wait)
            self._next_at = time.monotonic() + self._gap
            self.requests += 1
            try:
                response = await self._http.get(
                    url, params=params, headers={"User-Agent": self._agent}
                )
            except httpx.TimeoutException as error:
                raise ProviderError("timeout") from error
            except httpx.HTTPError as error:
                raise ProviderError("http_error", type(error).__name__) from error
            if response.status_code == 429:
                retry = response.headers.get("retry-after", "")
                # Don't come back before the server allows it (also for other jobs).
                self._next_at = time.monotonic() + (int(retry) if retry.isdigit() else 5)
                raise ProviderError("rate_limited", retry)
            if response.status_code == 404:
                raise ProviderError("not_found")
            if response.status_code != 200:
                raise ProviderError(f"http_{response.status_code}")
            try:
                data = response.json()
            except ValueError as error:
                raise ProviderError("bad_response", "not JSON") from error
            if not isinstance(data, dict):
                raise ProviderError("bad_response", "not an object")
            return data

    async def _search(self, text: str) -> list[dict[str, Any]]:
        data = await self._get(
            WIKIDATA_API,
            {
                "action": "wbsearchentities",
                "search": text,
                "language": "en",
                "type": "item",
                "limit": 7,
                "format": "json",
            },
        )
        return [h for h in data.get("search") or [] if isinstance(h, dict) and "id" in h]

    async def _entities(self, ids: list[str], props: str) -> dict[str, Any]:
        if not ids:
            return {}
        data = await self._get(
            WIKIDATA_API,
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[:50]),
                "props": props,
                "languages": "en",
                "sitefilter": "enwiki",
                "format": "json",
            },
        )
        return data.get("entities") or {}

    async def profile(self, company: str) -> CompanyFacts | None:
        """None when no item is certainly this company."""
        chosen: str | None = None
        entities: dict[str, Any] = {}
        for text in (company, f"{company} Inc"):
            hits = await self._search(text)
            entities = await self._entities(
                [h["id"] for h in hits], "claims|labels|descriptions|sitelinks"
            )
            # Wikidata ranks "Snowflake" the crystal above Snowflake Inc.; the second search
            # ("... Inc") finds the company when the plain name doesn't.
            chosen = pick_company(company, hits, entities)
            if chosen:
                break
        if chosen is None:
            return None
        facts, pending = parse_entity(entities[chosen])
        if pending:
            apply_labels(facts, await self._entities(sorted(pending), "labels"))
        if facts.enwiki_title:
            try:
                page = await self._get(
                    WIKIPEDIA_SUMMARY + urllib.parse.quote(facts.enwiki_title.replace(" ", "_"))
                )
                extract = page.get("extract")
                facts.summary = (
                    " ".join(extract.split())[:1200] if isinstance(extract, str) else None
                )
                url = ((page.get("content_urls") or {}).get("desktop") or {}).get("page")
                facts.wikipedia_url = (
                    url if isinstance(url, str) and url.startswith("https://") else None
                )
            except ProviderError as error:
                if error.code != "not_found":
                    raise
        return facts
