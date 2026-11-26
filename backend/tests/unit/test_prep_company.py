"""Company profile matching and parsing (Wikidata / Wikipedia), without the network.

Entity payloads follow the shapes the live API returned on 2026-11-24 (Salesforce Q941127,
Stripe Q7624104, the school "Pinecrest Schools" Q126220980), trimmed to what is used.
"""

from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.prep.company import (
    Wikimedia,
    apply_labels,
    company_key,
    parse_entity,
    pick_company,
)
from app.prep.providers import ProviderError


def snak(value: Any) -> dict[str, Any]:
    return {"datavalue": {"value": value}}


def claim(value: Any, *, rank: str = "normal", when: str | None = None, **quals: Any) -> dict:
    qualifiers: dict[str, Any] = {k: [snak(v)] for k, v in quals.items()}
    if when:
        qualifiers["P585"] = [snak({"time": when})]
    return {"rank": rank, "mainsnak": snak(value), "qualifiers": qualifiers}


def item(qid: str) -> dict[str, str]:
    return {"id": qid}


SALESFORCE = {
    "id": "Q941127",
    "labels": {"en": {"value": "Salesforce"}},
    "descriptions": {"en": {"value": "American cloud-based software company"}},
    "sitelinks": {"enwiki": {"title": "Salesforce"}},
    "claims": {
        "P571": [claim({"time": "+1999-02-03T00:00:00Z", "precision": 11})],
        "P159": [claim(item("Q14684154"))],
        "P169": [claim(item("Q1521908"))],
        "P452": [claim(item("Q483639"))],
        "P856": [claim("https://www.salesforce.com")],
        "P414": [claim(item("Q13677"), P249="CRM")],
        "P1128": [
            claim({"amount": "+30000", "unit": "1"}, when="+2018-00-00T00:00:00Z"),
            claim({"amount": "+35000", "unit": "1"}, when="+2019-00-00T00:00:00Z"),
        ],
        "P2139": [
            claim(
                {"amount": "+34857000000", "unit": "http://www.wikidata.org/entity/Q4917"},
                when="+2023-00-00T00:00:00Z",
            ),
            claim(
                {"amount": "+37895000000", "unit": "http://www.wikidata.org/entity/Q4917"},
                when="+2024-00-00T00:00:00Z",
            ),
            claim(
                {"amount": "+1", "unit": "http://www.wikidata.org/entity/Q4917"},
                rank="deprecated",
                when="+2025-00-00T00:00:00Z",
            ),
        ],
        "P2295": [
            claim(
                {"amount": "+6197000000", "unit": "http://www.wikidata.org/entity/Q999"},
                when="+2024-00-00T00:00:00Z",
            )
        ],
    },
}
SCHOOL = {  # a real school with the demo company's name: no company facts
    "id": "Q126220980",
    "labels": {"en": {"value": "Pinecrest Schools"}},
    "claims": {"P31": [claim(item("Q9826"))], "P17": [claim(item("Q1033"))]},
}


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("Snowflake Inc.", "snowflake"),
        ("Infosys limited", "infosys"),
        ("Stripe, LLC", "stripe"),
        ("Procter & Gamble Co.", "procter and gamble"),
        ("The Home Depot", "home depot"),
    ],
)
def test_company_key_ignores_legal_suffixes(name: str, key: str) -> None:
    assert company_key(name) == key


def test_pick_is_certain_or_nothing() -> None:
    entities = {"Q941127": SALESFORCE, "Q126220980": SCHOOL}
    # Same name once suffixes are removed, and it has company facts.
    assert pick_company("Salesforce, Inc.", [{"id": "Q941127"}], entities) == "Q941127"
    # A school with the same name has no company facts: never a profile.
    assert pick_company("Pinecrest Schools", [{"id": "Q126220980"}], entities) is None
    # A company with a different name is not "close enough".
    assert pick_company("Salesforce Ventures", [{"id": "Q941127"}], entities) is None
    # An alias match counts (Wikidata says which text matched).
    hit = {"id": "Q941127", "match": {"type": "alias", "text": "SFDC"}}
    assert pick_company("SFDC", [hit], entities) == "Q941127"


def test_parse_keeps_latest_dated_values_and_drops_deprecated() -> None:
    facts, pending = parse_entity(SALESFORCE)
    assert facts.founded_year == 1999 and facts.website == "https://www.salesforce.com"
    assert facts.ticker == "CRM"
    assert facts.employees is not None and facts.employees.amount == Decimal(35000)
    assert facts.employees.as_of == "2019"  # shown as "as of 2019", not as current
    assert facts.revenue is not None
    assert (facts.revenue.amount, facts.revenue.currency, facts.revenue.as_of) == (
        Decimal(37895000000),
        "USD",
        "2024",
    )
    # Labels still needed: HQ, CEO, industry, exchange and the unknown currency Q999.
    assert pending == {"Q14684154", "Q1521908", "Q483639", "Q13677", "Q999"}
    labels = {
        "Q14684154": {"labels": {"en": {"value": "Salesforce Tower"}}},
        "Q1521908": {"labels": {"en": {"value": "Marc Benioff"}}},
        "Q483639": {"labels": {"en": {"value": "cloud computing"}}},
        "Q13677": {"labels": {"en": {"value": "New York Stock Exchange"}}},
        "Q999": {"labels": {"en": {"value": "Some Dollar"}}},
    }
    apply_labels(facts, labels)
    assert (facts.headquarters, facts.ceo, facts.industry, facts.exchange) == (
        "Salesforce Tower",
        "Marc Benioff",
        "cloud computing",
        "New York Stock Exchange",
    )
    assert facts.net_income is not None and facts.net_income.currency == "Some Dollar"


async def test_rate_limit_respects_retry_after_and_sends_contact() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(429, headers={"retry-after": "15"}, text="slow down")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        wikimedia = Wikimedia(http, "https://example.org/jd-scorer", gap_seconds=0)
        with pytest.raises(ProviderError) as error:
            await wikimedia.profile("Salesforce")
    assert error.value.code == "rate_limited" and len(seen) == 1
    agent = seen[0].headers["User-Agent"]
    assert agent.startswith("jd-scorer-bot/0.1 (https://example.org/jd-scorer)")
    # The next request waits for Retry-After instead of hammering the API.
    assert wikimedia._next_at > 0


async def test_a_long_retry_after_gives_up_instead_of_blocking_a_worker() -> None:
    import time

    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"retry-after": "1800"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        wikimedia = Wikimedia(http, None, gap_seconds=0)
        with pytest.raises(ProviderError):
            await wikimedia.profile("Salesforce")
        started = time.monotonic()
        with pytest.raises(ProviderError) as error:
            await wikimedia.profile("Stripe")  # still inside the 30-minute Retry-After
    assert error.value.code == "rate_limited" and calls == 1
    assert time.monotonic() - started < 1  # no 30-minute sleep holding the lock
