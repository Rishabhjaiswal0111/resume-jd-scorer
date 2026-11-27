"""Role rules (roles.toml) on titles taken from real careers sites (sync of 2026-11-26),
and the config files' own checks."""

from pathlib import Path

import pytest

from app.openings import config
from app.openings.classify import classify

ROLES = config.load().roles


@pytest.mark.parametrize(
    ("title", "family"),
    [
        ("Business Analyst I, CMT", "business_analyst"),
        ("Senior Product Associate", "product_management"),
        ("Product Manager II - SmartHub, Amazon Smart Commerce", "product_management"),
        ("Sr. Key Account Manager, Omnichannel", "sales_bd"),
        ("Solutions Engineer", "sales_bd"),  # before the broad "engineer"
        ("Applied Scientist II, Detail Page", "data_science_ml"),
        ("Reference Data Analyst", "data_analytics"),
        ("Lead Software Engineer - Java/Python/Golang/AWS/Kubernetes", "software_engineering"),
        ("Valuation Controller-Associate", "finance"),
        ("Cash & Collateral Management Senior Analyst", "finance"),
        ("Campaign Manager, Campaign & Creative Management", "marketing_brand"),
        ("Sourcing Recruiter, Amazon University Talent Acquisition", "hr_people"),
        ("Area Manager, Fulfillment & Operations Management", "operations_supply"),
        ("Sr. Project Construction Manager , Data Center Capacity Delivery", "operations_supply"),
        ("Senior Associate - Fraud Strategy", "finance"),
        ("Strategy Consultant", "consulting_strategy"),
        ("Management Trainee - Sales & Marketing", "sales_bd"),
        ("Clinical Development Scientist", "science_clinical"),
        ("Senior UX Designer, Design", "design"),
        # PwC writes titles with underscores (word characters to a regex).
        ("IN_Senior Associate_SAP MM_Enterprise Apps-SAP_Advisory_pune", "software_engineering"),
        ("Analyst", "other"),
    ],
)
def test_family(title: str, family: str) -> None:
    assert classify(ROLES, title).role_family == family


def test_department_is_used_only_when_the_title_says_nothing() -> None:
    assert classify(ROLES, "Associate", "Finance").role_family == "finance"
    assert classify(ROLES, "Data Analyst", "Engineering").role_family == "data_analytics"


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Summer Analyst Intern", "intern"),
        ("Graduate Trainee - Finance", "entry"),
        ("Business Analyst I, CMT", "entry"),
        ("Vice President - Transactions", "leadership"),
        ("Applications Support Sr Analyst - Assistant Vice President", "mid_manager"),  # AVP
        ("Senior Manager, Business Enablement", "mid_manager"),
        ("Senior Software Engineer", "senior"),
        ("Fund Servicing Analyst", "mid"),
    ],
)
def test_seniority(title: str, level: str) -> None:
    assert classify(ROLES, title).seniority == level


def test_tracks() -> None:
    assert classify(ROLES, "Business Analyst").tracks == ("mba",)
    assert classify(ROLES, "Software Engineer").tracks == ("engineering",)
    assert set(classify(ROLES, "Data Analyst").tracks) == {"mba", "engineering"}
    assert classify(ROLES, "Clinical Development Scientist").tracks == ()


def test_mba_mention_needs_a_description() -> None:
    assert classify(ROLES, "Associate").mentions_mba is None
    assert classify(ROLES, "Associate", description="Qualification: PGDM / MBA").mentions_mba
    assert classify(ROLES, "Associate", description="B.Tech required").mentions_mba is False
    assert classify(ROLES, "MBA Intern").mentions_mba is True
    # Not inside other words
    assert classify(ROLES, "Associate", description="Embassy road office").mentions_mba is False


# ---------------------------------------------------------------- config checks


def test_shipped_config_is_valid() -> None:
    cfg = config.load()
    assert 50 <= len(cfg.companies.enabled) <= 80
    assert len({c.key for c in cfg.companies.company}) == len(cfg.companies.company)


def _companies(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "companies.toml"
    path.write_text('[region]\nname = "India"\niso2 = "IN"\niso3 = "IND"\n\n' + body)
    return path


def test_a_company_missing_what_its_source_needs_fails_loudly(tmp_path: Path) -> None:
    path = _companies(
        tmp_path,
        '[[company]]\nkey = "acme"\nname = "Acme"\nsector = "Tech"\nsource = "workday"\n'
        'tenant = "acme"\n',
    )
    with pytest.raises(ValueError, match="acme: source workday needs pod, site"):
        config.load(companies_file=path)


def test_duplicate_company_keys_fail(tmp_path: Path) -> None:
    block = '[[company]]\nkey = "a"\nname = "A"\nsector = "S"\nsource = "amazon"\n'
    with pytest.raises(ValueError, match="used twice"):
        config.load(companies_file=_companies(tmp_path, block + block))


def test_bad_role_pattern_fails(tmp_path: Path) -> None:
    text = config.DEFAULT_ROLES_FILE.read_text().replace(
        'patterns = ["designer",', 'patterns = ["designer(",'
    )
    path = tmp_path / "roles.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match="family design: bad pattern"):
        config.load(roles_file=path)


def test_region_pattern() -> None:
    region = config.load().companies.region
    pattern = region.pattern()
    for place in ("Bengaluru, KA", "IN - Bengaluru, India", "Mumbai, MH, IN, 400028", "Pune, IN"):
        assert pattern.search(place), place
    for place in ("London, United Kingdom", "Indianapolis, IN, US", "Singapore"):
        assert not pattern.search(place), place
