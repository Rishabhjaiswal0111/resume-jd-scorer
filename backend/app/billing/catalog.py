"""The plan catalogue, version 1 (docs/plan-plans-limits-admin-console.md §6-7, ADR-0018).

This is the seed: `ensure_catalog` writes any plan version missing from `plans`. After that
the database is the source of truth: the admin console makes new versions there, and a
client keeps its version until it is moved. Change a limit with a new version, not here
(an edit here never reaches a plan that is already stored).

Entitlements have two parts:
- features: on / off (a missing feature is off).
- limits: numbers. Meters (METERS) are per usage period; the rest are static caps.
  Institute meters are per student and multiplied by the contracted seats (the pool).
  A missing limit means "no limit".
"""

from typing import Any

# Per usage period (a month, or the whole trial).
PERIOD_METERS = ("job_added", "open_search", "match_check", "publish")
# Institute limits given per student (pool = value x seats_contracted).
PER_STUDENT = ("match_check",)

FEATURES = (
    "feed_all_companies",  # every company's openings, not only the followed ones
    "prep_videos",  # role and skill videos in prep
    "practice_all",  # every practice question + notes (else the top gap questions)
    "own_jobs",  # add any opening / Open Search result / pasted JD (direct students)
    "student_open_search",  # run your own Open Search
    "all_gaps",  # every gap across your jobs (else the top one)
    "resume_fixes",  # every resume fix for a job (students without it see one; docs/adr/0019)
    "csv_export",  # institutes: analytics as CSV
    "institute_logo",
)
STATIC_LIMITS = (
    "resumes",
    "follows",
    "feed_delay_hours",
    "practice_questions",  # without practice_all: how many questions
    "rechecks_per_job",
    "seats",  # institutes: students (trial cap)
    "staff_base",
    "staff_per_100",
    "programs",
)


def _student(*, jobs: int, searches: int, resumes: int, full: bool) -> dict[str, Any]:
    return {
        "features": {
            "feed_all_companies": full,
            "prep_videos": full,
            "practice_all": full,
            "all_gaps": full,
            "resume_fixes": full,
            "own_jobs": True,
            "student_open_search": True,
        },
        "limits": {
            "job_added": jobs,
            "open_search": searches,
            "resumes": resumes,
            "rechecks_per_job": 3,
            **({} if full else {"follows": 10, "feed_delay_hours": 24, "practice_questions": 3}),
        },
    }


def _institute(
    *,
    per_student: int,
    publish: int,
    staff: tuple[int, int],
    programs: int | None,
    csv: bool,
    logo: bool,
    seats: int | None = None,
    fixes: bool = False,
) -> dict[str, Any]:
    limits: dict[str, int] = {
        "match_check": per_student,
        "publish": publish,
        "staff_base": staff[0],
        "staff_per_100": staff[1],
        "rechecks_per_job": 3,
    }
    if programs is not None:
        limits["programs"] = programs
    if seats is not None:
        limits["seats"] = seats
    return {
        "features": {
            "feed_all_companies": True,
            "prep_videos": True,
            "practice_all": True,
            "all_gaps": True,
            "resume_fixes": fixes,
            "csv_export": csv,
            "institute_logo": logo,
        },
        "limits": limits,
    }


# code -> (audience, shown name, is_trial, trial_days, prices in paise, entitlements)
CATALOG: dict[str, tuple[str, str, bool, int | None, dict[str, int], dict[str, Any]]] = {
    "student_free": (
        "student",
        "Free",
        False,
        None,
        {},
        _student(jobs=3, searches=3, resumes=1, full=False),
    ),
    "student_trial": (
        "student",
        "Trial",
        True,
        7,
        {},
        _student(jobs=5, searches=5, resumes=3, full=True),
    ),
    "student_standard": (
        "student",
        "Standard",
        False,
        None,
        {"1": 29900},
        _student(jobs=30, searches=20, resumes=5, full=True),
    ),
    "student_intensive": (
        "student",
        "Intensive",
        False,
        None,
        {"1": 49900},
        _student(jobs=100, searches=60, resumes=10, full=True),
    ),
    "institute_trial": (
        "institute",
        "Trial",
        True,
        30,
        {},
        _institute(
            per_student=10,
            publish=20,
            staff=(3, 0),
            programs=3,
            csv=False,
            logo=False,
            seats=50,
            fixes=True,
        ),
    ),
    "institute_standard": (
        "institute",
        "Standard",
        False,
        None,
        {"100": 27900, "500": 24900, "1000": 22900},
        _institute(per_student=30, publish=200, staff=(5, 1), programs=None, csv=True, logo=False),
    ),
    "institute_intensive": (
        "institute",
        "Intensive",
        False,
        None,
        {"100": 44900, "500": 39900, "1000": 35900},
        _institute(
            per_student=100,
            publish=500,
            staff=(10, 2),
            programs=None,
            csv=True,
            logo=True,
            fixes=True,
        ),
    ),
}

# The version each entry above is written as. Bump a plan's number when its entry changes:
# `ensure_catalog` then adds that version, new clients get it, and existing clients stay on
# theirs until moved (admin console → Plans → Move).
# v2 (2026-12-11): resume fixes (docs/adr/0019).
VERSIONS: dict[str, int] = {
    "student_free": 1,
    "student_trial": 2,
    "student_standard": 2,
    "student_intensive": 2,
    "institute_trial": 2,
    "institute_standard": 1,
    "institute_intensive": 2,
}

STUDENT_DEFAULT = "student_free"
STUDENT_TRIAL = "student_trial"
INSTITUTE_TRIAL = "institute_trial"
# An institute that has none (the one migration 0024 made from the shared workspace).
INSTITUTE_DEFAULT = "institute_standard"


def price_for(prices: dict[str, int], seats: int | None) -> int:
    """Price per student a month (paise) for this size: the band at or below the seats."""
    if not prices:
        return 0
    bands = sorted((int(k), v) for k, v in prices.items())
    chosen = bands[0][1]
    for floor, value in bands:
        if (seats or 0) >= floor:
            chosen = value
    return chosen
