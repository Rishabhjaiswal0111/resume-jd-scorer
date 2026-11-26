"""Content rules: what may be shown to a candidate (app/prep/content.py)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.prep.content import (
    RULES_VERSION,
    VideoFacts,
    relevance_reason,
    role_words,
    unsafe_reason,
    video_reason,
)

NOW = datetime(2026, 11, 26, tzinfo=UTC)
GOOD = VideoFacts(
    duration_seconds=900,
    view_count=50_000,
    category_id="27",
    privacy="public",
    embeddable=True,
    live="none",
)
TITLE = "Top 25 Python Interview Questions and Answers"


def check(facts: VideoFacts = GOOD, title: str = TITLE, **kw: object) -> str | None:
    args: dict = {
        "title": title,
        "published_at": NOW - timedelta(days=200),
        "section": "skill",
        "topic": "Python",
        "now": NOW,
    } | kw
    return video_reason(facts, **args)


def test_a_good_video_is_kept() -> None:
    assert check() is None
    assert RULES_VERSION >= 2


@pytest.mark.parametrize(
    ("facts", "reason"),
    [
        (VideoFacts(returned=False), "unavailable"),
        (VideoFacts(**{**GOOD.__dict__, "age_restricted": True}), "age_restricted"),
        (VideoFacts(**{**GOOD.__dict__, "privacy": "unlisted"}), "not_public"),
        (VideoFacts(**{**GOOD.__dict__, "embeddable": False}), "not_embeddable"),
        (VideoFacts(**{**GOOD.__dict__, "live": "upcoming"}), "live"),
        (VideoFacts(**{**GOOD.__dict__, "category_id": "10"}), "category_10"),  # Music
        (VideoFacts(**{**GOOD.__dict__, "category_id": "20"}), "category_20"),  # Gaming
        (VideoFacts(**{**GOOD.__dict__, "category_id": "23"}), "category_23"),  # Comedy
        (VideoFacts(**{**GOOD.__dict__, "duration_seconds": 45}), "too_short"),
        (VideoFacts(**{**GOOD.__dict__, "duration_seconds": 5 * 3600}), "too_long"),
        (VideoFacts(**{**GOOD.__dict__, "view_count": 120}), "few_views"),
        (VideoFacts(**{**GOOD.__dict__, "region_allowed": ("US",)}), "region"),
    ],
)
def test_youtube_facts_that_drop_a_video(facts: VideoFacts, reason: str) -> None:
    assert check(facts) == reason


def test_region_rules() -> None:
    blocked_in_india = VideoFacts(**{**GOOD.__dict__, "region_blocked": ("IN",)})
    assert check(blocked_in_india, region="IN") == "region"
    assert check(blocked_in_india, region="GB") is None
    us_only = VideoFacts(**{**GOOD.__dict__, "region_allowed": ("US", "CA")})
    assert check(us_only, region="US") is None


def test_old_videos_are_dropped() -> None:
    assert check(published_at=NOW - timedelta(days=365 * 5)) == "too_old"


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        ("Python interview questions sexy edition", "blocked_word:sexy"),
        ("Python interview NSFW questions", "blocked_word:nsfw"),
        ("Python interview questions — WTF fuck this", "blocked_word:fuck"),
        ("Google Python interview questions LEAKED", "misleading"),
        ("Leaked answers: Python interview questions", "misleading"),
        ("Guaranteed job offer: Python interview questions", "misleading"),
        ("100% selection Python interview questions", "misleading"),
        ("Crack any Python interview in 5 minutes", "misleading"),
        ("Python interview questions free download PDF", "misleading"),
        ("How to cheat in a Python coding interview", "misleading"),
        ("Proxy interview for Python jobs", "misleading"),
        ("Fake experience certificates for Python interview", "misleading"),
        ("Earn money with Python interview questions", "misleading"),
        ("PYTHON INTERVIEW QUESTIONS YOU MUST KNOW", "clickbait_caps"),
        ("Python interview questions 😱🔥💯", "clickbait_punctuation"),
        ("Python interview questions!!!", "clickbait_punctuation"),
    ],
)
def test_unsafe_titles(title: str, reason: str) -> None:
    assert unsafe_reason(title) == reason
    assert check(title=title) == reason


@pytest.mark.parametrize(
    "title",
    [
        "Top 25 Python Interview Questions and Answers",
        "Python Mock Interview (Senior Engineer)",
        "How to prepare for a Python developer interview",
        "Essex-based Python meetup: interview prep Q&A",  # 'sex' only as a whole word
        "SQL interview: GROUP BY explained",  # short capitals are fine
    ],
)
def test_ordinary_titles_are_not_unsafe(title: str) -> None:
    assert unsafe_reason(title) is None


@pytest.mark.parametrize(
    ("title", "section", "topic", "reason"),
    [
        ("Python interview questions", "skill", "Python", None),
        ("PostgreSQL interview questions", "skill", "postgresql", None),
        ("Java interview questions", "skill", "Python", "off_topic"),
        ("Monty Python best sketches", "skill", "Python", "not_interview"),
        ("Python tutorial for beginners", "skill", "Python", "not_interview"),
        ("Backend Engineer interview questions", "role", "Senior Backend Engineer", None),
        ("Software Engineer interview tips", "role", "Senior Backend Engineer", "off_topic"),
        ("Account Executive mock interview", "role", "Account Executive", None),
        ("Machine Learning Engineer interview", "role", "Senior Machine Learning Engineer", None),
        ("Machine design interview", "role", "Senior Machine Learning Engineer", "off_topic"),
    ],
)
def test_relevance(title: str, section: str, topic: str, reason: str | None) -> None:
    assert relevance_reason(title, section=section, topic=topic) == reason


def test_role_words_drop_seniority() -> None:
    assert role_words("Senior Backend Engineer II") == ["backend", "engineer"]
    assert role_words("Lead Data Engineer") == ["data", "engineer"]
