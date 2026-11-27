"""Content rules: what may be shown to a candidate (app/prep/content.py)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.prep.content import (
    RULES_VERSION,
    VideoFacts,
    quality,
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
    # For videos, any emoji is already unprofessional (headlines keep the 3-emoji rule).
    assert check(title=title) == ("emoji" if "😱" in title else reason)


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


# ---------------------------------------------------------------- v3: English, professional


def with_(**changes: object) -> VideoFacts:
    return VideoFacts(**{**GOOD.__dict__, **changes})  # type: ignore[arg-type]


Q = "Python Interview Questions"


@pytest.mark.parametrize(
    ("facts", "title", "reason"),
    [
        # YouTube's own language fields win when set.
        (VideoFacts(audio_language="hi"), "Python Interview Questions and Answers", "not_english"),
        (VideoFacts(audio_language="en-IN"), "Python Interview Questions and Answers", None),
        (
            VideoFacts(default_language="ta"),
            "Python Interview Questions and Answers",
            "not_english",
        ),
        # Audio says English: a Hindi title language setting doesn't override it.
        (
            VideoFacts(audio_language="en", default_language="hi"),
            "Python Interview Questions",
            None,
        ),
        # No language set: the title's script and explicit statements decide.
        (VideoFacts(), "Python इंटरव्यू प्रश्न", "not_english"),
        (VideoFacts(), "Python Interview Questions in Hindi", "not_english"),
        (VideoFacts(), "Python Interview Questions (Hinglish)", "not_english"),
        (
            VideoFacts(description="Complete Python interview prep explained in Telugu."),
            "Python Interview Questions",
            "not_english",
        ),
        # A description that only lists languages as tags is not a statement.
        (
            VideoFacts(description="tags: java, python, hindi, english"),
            "Python Interview Questions",
            None,
        ),
        # Accented Latin letters are not another script.
        (VideoFacts(), "Python Interview Questions: Résumé tips", None),
    ],
)
def test_videos_must_be_in_english(facts: VideoFacts, title: str, reason: str | None) -> None:
    full = VideoFacts(
        **{
            **GOOD.__dict__,
            **{k: v for k, v in facts.__dict__.items() if v not in (None, (), True)},
        }
    )
    assert check(full, title=title) == reason


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        # Real titles stored under v2 (2026-11-26).
        ("🚀 Top 20 Python Interview Questions | Real Answers", "emoji"),
        ("Python Interview Questions That Helped Students Crack a 31 LPA Package", "salary_bait"),
        ("3+ yrs Python LIVE Interview #interviewquestions #python", "hashtags"),
        ("Python Interview Questions for 12 lakhs CTC roles", "salary_bait"),
        # Not bait: C# is a language, numbers alone are fine.
        ("C# and Python Interview Questions: Top 25", None),
        ("Top 25 Python Interview Questions and Answers", None),
    ],
)
def test_videos_must_look_professional(title: str, reason: str | None) -> None:
    assert check(title=title) == reason


def test_small_channels_and_short_videos_are_dropped() -> None:
    small = VideoFacts(**{**GOOD.__dict__, "channel_subscribers": 900})
    assert check(small) == "small_channel"
    hidden = VideoFacts(**{**GOOD.__dict__, "channel_subscribers": None})
    assert check(hidden) is None  # hidden count: the rule doesn't apply
    teaser = VideoFacts(**{**GOOD.__dict__, "duration_seconds": 200})
    assert check(teaser) == "too_short"
    stream = VideoFacts(**{**GOOD.__dict__, "duration_seconds": 2 * 3600})
    assert check(stream) == "too_long"
    few = VideoFacts(**{**GOOD.__dict__, "view_count": 3190})
    assert check(few) == "few_views"


def test_quality_ranks_reach_channel_and_length_over_youtube_order() -> None:
    seo = VideoFacts(
        **{
            **GOOD.__dict__,
            "view_count": 6000,
            "channel_subscribers": 15_000,
            "duration_seconds": 3000,
        }
    )
    expert = VideoFacts(
        **{
            **GOOD.__dict__,
            "view_count": 400_000,
            "channel_subscribers": 900_000,
            "duration_seconds": 1100,
        }
    )
    recent = NOW - timedelta(days=100)
    assert quality(expert, recent, 5, NOW) > quality(seo, recent, 0, NOW)
    old = NOW - timedelta(days=3 * 365)
    assert quality(expert, recent, 1, NOW) > quality(expert, old, 0, NOW)


def test_company_interview_videos_allow_smaller_channels_but_keep_every_other_rule() -> None:
    # Real titles from the live "Asian Paints interview experience" search (2026-11-27).
    small = with_(view_count=2400, channel_subscribers=3100, audio_language="en")
    title = "How I Cleared Asian Paints Campus Selection in My First Attempt | GD+PI+RM Round"
    assert check(small, title=title, section="role", topic="Asian Paints interview") is None
    # The same reach for a general skill search is too small.
    assert (
        check(small, title="Python Interview Questions", section="skill", topic="Python")
        == "few_views"
    )
    tiny = with_(view_count=300, audio_language="en")
    assert check(tiny, title=title, section="role", topic="Asian Paints interview") == "few_views"
    tagged = "Asian Paints Interview Experience | Graduate Engineer Trainee | #TIET2023"
    assert check(small, title=tagged, section="role", topic="Asian Paints interview") == "hashtags"
    hindi = "Asian Paints Interview Experience in Hindi"
    assert (
        check(small, title=hindi, section="role", topic="Asian Paints interview") == "not_english"
    )


def test_styled_unicode_titles_are_clickbait_not_another_language() -> None:
    assert check(title="\U0001d5e7\U0001d5f5\U0001d5f2 Python Interview Questions") == "styled_text"


def test_company_interview_videos_must_state_english_audio() -> None:
    unknown = with_(view_count=40_000, channel_subscribers=3400)  # "TJ VLOGGER", live
    title = "Asian Paints Interviews | Manager & RM Round | Campus Placement"
    assert check(unknown, title=title, section="role", topic="Asian Paints interview") == (
        "language_unknown"
    )
    # General searches keep the softer checks: big channels rarely set it either.
    assert check(with_(), title="Python Interview Questions") is None
