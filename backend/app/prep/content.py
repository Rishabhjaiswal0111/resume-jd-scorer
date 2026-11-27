"""What may be shown to a candidate: rules applied to every video and headline found.

Search results are untrusted. YouTube's own safeSearch=strict only "tries to exclude"
restricted content (developers.google.com/youtube/v3/docs/search/list), so nothing here
relies on it alone. Each rule returns the reason an item is dropped (None = keep); the
reason is stored with the search (prep_fetches.searches[].dropped) so filtering can be
audited and corrected. Layers, cheapest first:

1. Facts YouTube states about the video (videos.list, 1 unit for up to 50 ids):
   age-restricted, not public, not embeddable (it couldn't play on the candidate's page),
   live / upcoming, blocked in the region, category outside the allowed ones.
2. Trust: length 4 - 90 min, at least MIN_VIEWS views, a channel with at least
   MIN_CHANNEL_SUBSCRIBERS subscribers (when YouTube shows it), not older than MAX_AGE_YEARS.
3. English: YouTube's stated audio / title language, the title's script, and titles or
   descriptions saying the video is in another language ("in Hindi", "Hinglish").
4. Professional: no emoji, hashtags or salary bait ("31 LPA package") in the title.
5. Relevance: the title names the skill (or the role) and is about interviews.
6. Language: adult / profane words, scam and misleading promises, clickbait (shouting).
   Applies to news headlines too.

What is kept is ranked by `quality` (reach, channel size, length, age), not YouTube's
relevance order alone: the top of a search is often a course-seller's SEO upload.

Bump RULES_VERSION whenever a rule changes: stored searches made under older rules are
then searched again once (instead of being reused for good).
"""

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

RULES_VERSION = 4

# v3 (2026-11-27), from the 23 videos stored for 3 real jobs: emoji and salary-bait titles,
# typo-ridden uploads from tiny channels and Hindi-audio videos with English titles got
# through v2.
MIN_VIDEO_SECONDS = 240  # under 4 minutes: a Short or a teaser, no room to explain
MAX_VIDEO_SECONDS = 90 * 60  # longer: recorded live streams and full courses
MIN_VIEWS = 5000
MIN_CHANNEL_SUBSCRIBERS = 10_000
# "How <company> interviews" videos are past candidates' own accounts (GD, PI and RM
# rounds): the most useful prep for a campus hire, and by nature from small channels. Live
# (Asian Paints, 2026-11-27): all 14 English ones failed the general reach limits. They
# keep every other rule (English, no emoji / hashtags / bait, safe, on topic).
NICHE_MIN_VIEWS = 1000
NICHE_MIN_CHANNEL_SUBSCRIBERS = 1000
MAX_AGE_YEARS = 4


def is_niche(section: str, topic: str) -> bool:
    """A company-interview search (queries.build_queries: topic "<company> interview")."""
    return section == "role" and topic.endswith(" interview")


# YouTube video categories (videoCategories, US list) kept. Creators' uploads default to
# People & Blogs, where most interview-prep channels live; Music, Gaming, Comedy,
# Entertainment, Film, Sports, News & Politics, ... are dropped.
ALLOWED_CATEGORIES = {
    "22": "People & Blogs",
    "26": "Howto & Style",
    "27": "Education",
    "28": "Science & Technology",
}

INTERVIEW_WORDS = (
    "interview",
    "interviews",
    "interviewing",
    "question",
    "questions",
    "prepare",
    "preparation",
    "prep",
    "mock",
    "q&a",
    "faq",
)

# How a company hires campus candidates, in the titles of past candidates' accounts
# ("How I Cleared Asian Paints Campus Selection | GD+PI+RM Round"): company searches only.
PLACEMENT_WORDS = (
    "selection",
    "placement",
    "placements",
    "campus",
    "round",
    "rounds",
    "gd",
    "pi",
    "experience",
    "hired",
    "recruitment",
    "process",
)

# Whole words only (so "Essex" or "Scunthorpe" don't trip them).
_BLOCKED_WORDS = (
    "sex",
    "sexy",
    "sexual",
    "porn",
    "porno",
    "nude",
    "nudes",
    "naked",
    "nsfw",
    "xxx",
    "onlyfans",
    "erotic",
    "hentai",
    "boobs",
    "fuck",
    "fucking",
    "shit",
    "bitch",
    "bastard",
    "dick",
    "pussy",
    "slut",
    "whore",
    "rape",
    "18+",
)
_BLOCKED = re.compile(
    r"(?<![a-z0-9])(" + "|".join(re.escape(w) for w in _BLOCKED_WORDS) + r")(?![a-z0-9])", re.I
)

# Promises no honest prep material makes, and ways to cheat.
_MISLEADING = [
    re.compile(p, re.I)
    for p in (
        r"\bleak(ed|s)?\b.*\b(questions?|papers?|answers?)\b",
        r"\b(questions?|papers?|answers?)\b.*\bleak(ed|s)?\b",
        r"\bguarantee[ds]?\b.*\b(job|offer|selection|placement|hire|hired)\b",
        r"\b100\s?%\s*(job|selection|placement|guaranteed|success)",
        r"\bcrack\b.*\binterviews?\b.*\bin\s+\d+\s*(sec|second|min|minute|hour|day)s?\b",
        r"\b(free|paid)\s+download\b",
        r"\bcheat(ing|s)?\b",
        r"\bproxy\s+interviews?\b",
        r"\bfake\s+(experience|certificates?|resumes?|cv|offer)\b",
        r"\b(earn|make)\s+(money|\$|₹)",
        r"\bgiveaway\b",
        r"\bwithout\s+(any\s+)?(preparation|studying|knowledge)\b",
    )
]
_EMOJI = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff]")
_LETTERS = re.compile(r"[A-Za-z]")
_SENIORITY = {
    "senior", "sr", "junior", "jr", "lead", "principal", "staff", "head", "chief",
    "associate", "intern", "trainee", "entry", "level", "mid", "i", "ii", "iii", "iv",
}  # fmt: skip


_NON_ENGLISH_LANGUAGES = (
    "hindi|hinglish|tamil|telugu|kannada|malayalam|marathi|bengali|bangla|urdu|gujarati"
    "|punjabi|odia|oriya|assamese|nepali|sinhala|arabic|spanish|español|portuguese"
    "|português|french|français|german|deutsch|indonesian|bahasa|vietnamese|tiếng|turkish"
)
# The title says the video is in another language: "(Hindi)", "in Tamil", "Hinglish".
_TITLE_LANGUAGE = re.compile(rf"(?<![a-z])({_NON_ENGLISH_LANGUAGES})(?![a-z])", re.I)
# Descriptions list many words (tags, SEO), so only an explicit statement counts.
_DESCRIPTION_LANGUAGE = re.compile(
    rf"\b(?:in|explained in|language:?|taught in|video is in)\s+({_NON_ENGLISH_LANGUAGES})\b"
    r"|\bhinglish\b",
    re.I,
)
# Mathematical bold / italic letters ("These 7 HR Questions" in U+1D5xx) used as fake
# bold text: clickbait, not another language.
_STYLED = re.compile("[\U0001d400-\U0001d7ff]")
_HASHTAG = re.compile(r"(?<![\w&])#[A-Za-z]")
_SALARY_BAIT = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:lpa|lakhs?|crores?|cr)\b|\bctc\b|\bsalary\s+hike\b"
    r"|\bhigh(?:est)?[- ]paying\b|\bpackage\s+of\b",
    re.I,
)


def _foreign_letters(text: str) -> int:
    """Letters outside the Latin script (Devanagari, Tamil, Arabic, CJK, ...)."""
    return sum(1 for ch in text if ch.isalpha() and not ("a" <= ch.lower() <= "z" or ch <= "ɏ"))


def _is_english(code: str | None) -> bool:
    return code is None or code.lower() in ("en", "zxx") or code.lower().startswith("en-")


def language_reason(
    title: str,
    *,
    description: str | None = None,
    audio_language: str | None = None,
    default_language: str | None = None,
) -> str | None:
    """Candidates get English videos only. YouTube's own language fields win; most uploads
    don't set them, so the title's script and explicit "in Hindi" statements are checked
    too."""
    if audio_language and not _is_english(audio_language):
        return "not_english"
    if not audio_language and default_language and not _is_english(default_language):
        return "not_english"
    if _foreign_letters(title) >= 2:
        return "not_english"
    if _TITLE_LANGUAGE.search(title):
        return "not_english"
    if description and (
        _DESCRIPTION_LANGUAGE.search(description) or _foreign_letters(description) >= 20
    ):
        return "not_english"
    return None


def professional_reason(title: str) -> str | None:
    """Titles a professional teaching channel doesn't use."""
    if _STYLED.search(title):
        return "styled_text"
    if _EMOJI.search(title):
        return "emoji"
    if _HASHTAG.search(title):
        return "hashtags"
    if _SALARY_BAIT.search(title):
        return "salary_bait"
    return None


def unsafe_reason(title: str) -> str | None:
    """Adult or profane words, misleading promises, clickbait. For videos and headlines."""
    if match := _BLOCKED.search(title):
        return f"blocked_word:{match.group(1).lower()}"
    for pattern in _MISLEADING:
        if pattern.search(title):
            return "misleading"
    letters = _LETTERS.findall(title)
    if len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.6:
        return "clickbait_caps"
    if len(_EMOJI.findall(title)) >= 3 or re.search(r"[!?]{3,}", title):
        return "clickbait_punctuation"
    return None


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]+", text.lower())


def _mentions(title: str, term: str) -> bool:
    """Whole-word, case-insensitive: 'postgresql' in 'PostgreSQL Interview Questions'."""
    pattern = r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])"
    return re.search(pattern, title.lower()) is not None


def role_words(role: str) -> list[str]:
    """'Senior Backend Engineer' -> ['backend', 'engineer']."""
    return [w for w in _words(role) if w not in _SENIORITY and len(w) > 1]


def relevance_reason(title: str, *, section: str, topic: str) -> str | None:
    """The title must name what was searched for, and be about interviews."""
    if section == "role":
        words = role_words(topic)
        if words:
            needed = len(words) if len(words) <= 2 else -(-2 * len(words) // 3)
            if sum(_mentions(title, w) for w in words) < needed:
                return "off_topic"
    elif not _mentions(title, topic):
        return "off_topic"
    about = INTERVIEW_WORDS + (PLACEMENT_WORDS if is_niche(section, topic) else ())
    if not any(_mentions(title, w) for w in about):
        return "not_interview"
    return None


@dataclass(frozen=True)
class VideoFacts:
    """What videos.list says about a video (None: YouTube didn't say)."""

    returned: bool = True  # False: not in the videos.list answer (removed, private)
    duration_seconds: int | None = None
    view_count: int | None = None
    category_id: str | None = None
    age_restricted: bool = False
    privacy: str | None = None  # public | unlisted | private
    embeddable: bool | None = None
    live: str | None = None  # none | live | upcoming
    region_allowed: tuple[str, ...] | None = None
    region_blocked: tuple[str, ...] = ()
    title: str | None = None  # the video's current title (the 30-day re-check renews it)
    audio_language: str | None = None  # snippet.defaultAudioLanguage ("en", "hi", "en-IN")
    default_language: str | None = None  # snippet.defaultLanguage (title / description)
    description: str | None = None  # first 1,000 characters
    channel_id: str | None = None
    channel_subscribers: int | None = None  # None: unknown or hidden by the channel


def video_reason(
    facts: VideoFacts,
    *,
    title: str,
    published_at: datetime | None,
    section: str,
    topic: str,
    region: str | None = None,
    now: datetime | None = None,
) -> str | None:
    """Why a found video must not be shown, or None to keep it."""
    if not facts.returned:
        return "unavailable"
    if facts.age_restricted:
        return "age_restricted"
    if facts.privacy not in (None, "public"):
        return "not_public"
    if facts.embeddable is False:
        return "not_embeddable"
    if facts.live not in (None, "none"):
        return "live"
    if facts.region_allowed is not None and (region is None or region not in facts.region_allowed):
        return "region"
    if region and region in facts.region_blocked:
        return "region"
    if facts.category_id is not None and facts.category_id not in ALLOWED_CATEGORIES:
        return f"category_{facts.category_id}"
    if facts.duration_seconds is not None:
        if facts.duration_seconds < MIN_VIDEO_SECONDS:
            return "too_short"
        if facts.duration_seconds > MAX_VIDEO_SECONDS:
            return "too_long"
    niche = is_niche(section, topic)
    if facts.view_count is not None and facts.view_count < (
        NICHE_MIN_VIEWS if niche else MIN_VIEWS
    ):
        return "few_views"
    if facts.channel_subscribers is not None and facts.channel_subscribers < (
        NICHE_MIN_CHANNEL_SUBSCRIBERS if niche else MIN_CHANNEL_SUBSCRIBERS
    ):
        return "small_channel"
    now = now or datetime.now(UTC)
    if published_at is not None and published_at < now - timedelta(days=365 * MAX_AGE_YEARS):
        return "too_old"
    if _STYLED.search(title):
        return "styled_text"
    # Small channels rarely say what language they speak; for them it must be stated:
    # live, half of the Asian Paints accounts said nothing (and may well be in Hindi).
    if niche and not (facts.audio_language and _is_english(facts.audio_language)):
        return "language_unknown"
    if reason := language_reason(
        title,
        description=facts.description,
        audio_language=facts.audio_language,
        default_language=facts.default_language,
    ):
        return reason
    if reason := professional_reason(title):
        return reason
    if reason := unsafe_reason(title):
        return reason
    return relevance_reason(title, section=section, topic=topic)


def quality(
    facts: VideoFacts | None,
    published_at: datetime | None,
    position: int,
    now: datetime | None = None,
) -> float:
    """Higher is better: reach (views), an established channel, a length that teaches
    (5-30 min), recency, and YouTube's own order as a small tiebreak."""
    if facts is None:
        return -position
    score = math.log10((facts.view_count or 0) + 1)
    if facts.channel_subscribers is not None:
        score += 0.5 * math.log10(facts.channel_subscribers + 1)
    else:
        score += 2.0  # unknown: as a mid-size channel
    seconds = facts.duration_seconds or 0
    if 300 <= seconds <= 1800:
        score += 1.0
    if published_at is not None:
        years = ((now or datetime.now(UTC)) - published_at).days / 365
        score -= 0.25 * max(years, 0)
    return score - 0.05 * position
