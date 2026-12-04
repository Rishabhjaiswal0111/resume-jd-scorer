"""Global search (JSearch) answers -> postings, against real search-v2 answers
(tests/fixtures/jsearch/, country=in, date_posted=week):
- search_fresher_india.json: "fresher jobs in India", 2026-12-03, every job dated;
- search_get_undated.json: "graduate engineer trainee", 2026-12-04, no job dated, two
  placeholder employers ("Recognized", "Leading")."""

import json
from datetime import UTC, datetime
from pathlib import Path

from app.openings import config, jsearch
from app.openings.config import Company

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "jsearch"
FIXTURE = FIXTURES / "search_fresher_india.json"
AT = datetime(2026, 12, 4, 9, 30, tzinfo=UTC)  # when the answer came
REGION = config.load().companies.region
FEED = Company(
    key="global-search",
    name="Global search",
    sector="Global search",
    source="jsearch",
    queries=("fresher jobs in India",),
)


def real() -> dict:  # type: ignore[type-arg]
    return json.loads(FIXTURE.read_text())  # type: ignore[no-any-return]


def test_every_job_in_the_real_answer_becomes_a_posting() -> None:
    postings, cursor = jsearch.parse(real(), REGION, AT)
    assert len(postings) == 10 and cursor  # a full page: a next page exists
    assert len({p.external_id for p in postings}) == 10
    assert all(len(p.external_id) <= 64 for p in postings)  # job_uid, not the 800-char id
    first = postings[0]
    assert first.employer == "PlanetSpark" and first.publisher == "LinkedIn"
    assert first.location == "New Delhi, Delhi, India"
    assert first.employment_type == "Full time"  # from FULLTIME, not the en-dash spelling
    assert first.posted_at.isoformat().startswith("2026-11-30")
    assert first.url.startswith("https://in.linkedin.com/jobs/view/")
    assert first.description and len(first.description) > 1000
    assert first.raw and first.raw["job_id"]  # everything kept


def test_employer_names_are_cleaned_and_places_filled_in() -> None:
    postings, _ = jsearch.parse(real(), REGION, AT)
    by_title = {p.title: p for p in postings}
    unh = by_title["Fresher"]
    assert unh.employer == "UNH MANAGEMENT SERVICES PRIVATE LIMITED"  # "X (X)" -> "X"
    assert unh.location == "India"  # no city, state or country given
    sp = by_title["Associate, Corporate Actions - Fresher"]
    assert sp.employer == "S&P Global" and sp.publisher == "Jooble"


def test_direct_apply_link_wins_and_other_countries_and_bad_jobs_are_left_out() -> None:
    data = real()
    jobs = data["data"]["jobs"]
    jobs[0]["apply_options"].append(
        {"publisher": "Careers", "apply_link": "https://acme.com/apply/1", "is_direct": True}
    )
    jobs[1]["job_country"] = "US"
    jobs[2]["job_apply_link"] = "javascript:alert(1)"
    jobs[2]["apply_options"] = []
    jobs[3]["employer_name"] = "Important Company of the Sector"  # a placeholder
    data["data"]["cursor"] = None
    postings, cursor = jsearch.parse(data, REGION, AT)
    assert cursor is None
    assert len(postings) == 7
    assert postings[0].url == "https://acme.com/apply/1"


def test_an_undated_answer_is_dated_when_it_came_and_placeholders_are_left_out() -> None:
    data = json.loads((FIXTURES / "search_get_undated.json").read_text())
    assert not any(jsearch.dated(j) for j in data["data"]["jobs"])
    postings, cursor = jsearch.parse(data, REGION, AT)
    assert cursor  # a full page: there is a next one
    assert len(postings) == 8  # 10 less "Recognized" and "Leading"
    assert {p.employer for p in postings} >= {"IMECO LTD", "Johnson Controls, Inc."}
    assert all(p.posted_at == AT for p in postings)


def test_placeholders_and_title_words() -> None:
    for name in ("Recognized", "LEADING", "Nameless", "Confidential company", "Important Group"):
        assert jsearch.employer(name) == "", name
    assert jsearch.employer("Leading Edge Systems") == "Leading Edge Systems"
    assert jsearch.employer("Important Engineering Works") == "Important Engineering Works"
    assert jsearch.words("GET (Graduate Engineer Trainee) - B.Tech") == (
        "get graduate engineer trainee b tech"
    )


def test_remote_jobs_and_the_timestamp_fallback() -> None:
    data = real()
    job = data["data"]["jobs"][0]
    job["job_is_remote"] = True
    job["job_posted_at_datetime_utc"] = None
    postings, _ = jsearch.parse(data, REGION, AT)
    assert postings[0].location == "Remote"
    assert postings[0].posted_at.isoformat().startswith("2026-11-30")


def test_search_params_and_cache_key() -> None:
    params = jsearch.search_params(FEED, "management trainee", "week", REGION)
    assert params == {
        "query": "management trainee",
        "country": "in",
        "date_posted": "week",
        "num_pages": "1",
    }
    narrower = jsearch.search_params(FEED, "management trainee", "3days", REGION)
    # The date window isn't part of the key: a recent wider page serves a narrower ask.
    assert jsearch.cache_key(params, 1) == jsearch.cache_key(narrower, 1)
    assert jsearch.cache_key(params, 1) != jsearch.cache_key(params, 2)
    other = jsearch.search_params(FEED, "entry level analyst", "week", REGION)
    assert jsearch.cache_key(params, 1) != jsearch.cache_key(other, 1)


def test_credits_from_the_billing_header() -> None:
    assert jsearch.credits_charged("Queries=1; Requests=1") == 1
    assert jsearch.credits_charged("Queries=1; Requests=3") == 3
    assert jsearch.credits_charged(None) == 1


def test_a_bad_answer_is_an_error() -> None:
    bad: object
    for bad in ({}, {"data": []}, {"data": {"jobs": None}}, []):
        try:
            jsearch.parse(bad, REGION, AT)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad!r}")


def test_the_feed_config_is_checked() -> None:
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="needs queries"):
        Company(key="g", name="G", sector="S", source="jsearch")
    with pytest.raises(ValidationError, match="job_requirements"):  # removed: see ADR-0017
        FEED.model_validate({**FEED.model_dump(), "job_requirements": ("no_experience",)})
    with pytest.raises(ValidationError, match="queries"):
        FEED.model_validate({**FEED.model_dump(), "queries": ("ok", "  ")})
    shipped = config.load().companies.get("global-search")
    assert shipped is not None and shipped.queries == jsearch.DEFAULT_QUERIES
    assert shipped.every_hours == jsearch.EVERY_HOURS
