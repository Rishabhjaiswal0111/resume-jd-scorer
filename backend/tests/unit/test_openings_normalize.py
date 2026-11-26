"""One format for locations and job types (app/openings/normalize.py). The cases are
real values stored from the careers sites on 2026-11-26."""

import pytest

from app.openings import config, normalize

REGION = config.load().companies.region


@pytest.mark.parametrize(
    ("text", "display", "cities"),
    [
        ("bangalore, India", "Bengaluru", ("Bengaluru",)),
        ("IN - Bengaluru, India", "Bengaluru", ("Bengaluru",)),
        ("IND-Bangalore-TowerE,RMZ Infin", "Bengaluru", ("Bengaluru",)),
        ("hosur road bangalore, India", "Bengaluru", ("Bengaluru",)),
        ("Hosur, Tamil Nadu", "Hosur", ("Hosur",)),
        ("INDIA - TAMIL NADU - COIMBATORE", "Coimbatore", ("Coimbatore",)),
        ("Gurgaon, HR, IN, 122010", "Gurugram", ("Gurugram",)),
        ("New Delhi, National Capital Territory, IN, 110037", "Delhi", ("Delhi",)),
        ("Navi Mumbai, MH", "Navi Mumbai", ("Navi Mumbai",)),  # not also Mumbai
        ("Mumbai / Bangalore", "Mumbai, Bengaluru", ("Mumbai", "Bengaluru")),
        (
            "Bengaluru; Gurugram; Mumbai; Pune; Chennai",
            "Bengaluru, Gurugram, Mumbai +2 more",
            ("Bengaluru", "Gurugram", "Mumbai", "Pune", "Chennai"),
        ),
        ("Kolkata (ex Calcutta)", "Kolkata", ("Kolkata",)),
        ("India (Remote)", "Remote", ()),
        ("Pune, India; Remote", "Pune or remote", ("Pune",)),
        # No listed city: the site's text, tidied.
        ("Kurli, MH, India", "Kurli", ()),
        ("DLF CYBERCITY 12B", "DLF Cybercity 12B", ()),
        ("KUMBALGODU, IND", "Kumbalgodu", ()),
        ("2 Locations", "Several locations", ()),
        ("", "India", ()),
        ("IN", "India", ()),
        # "Indianapolis" is not India's code; "Indore" is a city, not "IN".
        ("Indore, MP", "Indore", ("Indore",)),
    ],
)
def test_location(text: str, display: str, cities: tuple[str, ...]) -> None:
    place = normalize.location(text, REGION)
    assert (place.display, place.cities) == (display, cities)


def test_location_is_stable_on_its_own_output() -> None:
    # Re-deriving from an already-normalised value changes nothing.
    for text in ("Bengaluru, Pune", "Remote", "Kurli", "Several locations", "India"):
        assert normalize.location(text, REGION).display == text


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Full time", "Full time"),
        ("Full-time", "Full time"),
        ("FullTime", "Full time"),
        ("FULL_TIME", "Full time"),
        ("Full-time Employment", "Full time"),
        ("Full Time Employee", "Full time"),
        ("On-roll", "Full time"),
        ("Permanent", "Full time"),
        ("Intern", "Internship"),
        ("Intern - Full time", "Internship"),
        ("Fixed Term Contract", "Contract"),
        ("Part-time", "Part time"),
        ("Hybrid", None),  # where, not what kind: unknown
        (None, None),
    ],
)
def test_job_type(text: str | None, kind: str | None) -> None:
    assert normalize.job_type(text) == kind


def test_every_job_type_maps_to_itself() -> None:
    for kind in normalize.JOB_TYPES:
        assert normalize.job_type(kind) == kind


def test_a_city_listed_twice_is_refused() -> None:
    data = REGION.model_dump()
    data["city"] = [*data["city"], {"name": "Bangalore", "state": "Karnataka"}]
    with pytest.raises(ValueError, match="listed twice"):
        config.Region.model_validate(data)
