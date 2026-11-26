"""What may be shown to a candidate: rules applied to every video and headline found.

Search results are untrusted. YouTube's own safeSearch=strict only "tries to exclude"
restricted content (developers.google.com/youtube/v3/docs/search/list), so nothing here
relies on it alone. Each rule returns the reason an item is dropped (None = keep); the
reason is stored with the search (prep_fetches.searches[].dropped) so filtering can be
audited and corrected. Layers, cheapest first:

1. Facts YouTube states about the video (videos.list, 1 unit for up to 50 ids):
   age-restricted, not public, not embeddable (it couldn't play on the candidate's page),
   live / upcoming, blocked in the region, category outside the allowed ones.
2. Trust: length 2 min - 3 h, at least MIN_VIEWS views, not older than MAX_AGE_YEARS.
3. Relevance: the title names the skill (or the role) and is about interviews.
4. Language: adult / profane words, scam and misleading promises, clickbait (shouting,
   emoji walls). Applies to news headlines too.

Bump RULES_VERSION whenever a rule changes: stored searches made under older rules are
then searched again once (instead of being reused for good).
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

RULES_VERSION = 2

MIN_VIDEO_SECONDS = 120  # shorter is a Short: no room to explain anything
MAX_VIDEO_SECONDS = 3 * 3600
MIN_VIEWS = 1000
MAX_AGE_YEARS = 4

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
    if not any(_mentions(title, w) for w in INTERVIEW_WORDS):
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
    if facts.view_count is not None and facts.view_count < MIN_VIEWS:
        return "few_views"
    now = now or datetime.now(UTC)
    if published_at is not None and published_at < now - timedelta(days=365 * MAX_AGE_YEARS):
        return "too_old"
    if reason := unsafe_reason(title):
        return reason
    return relevance_reason(title, section=section, topic=topic)
