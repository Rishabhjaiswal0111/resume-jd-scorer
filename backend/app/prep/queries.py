"""Rubric -> search queries for interview-prep material. PURE: no I/O.

Rules, each from a live check against Google News (2026-11-24, docs/adr/0008):
- Topics are the job's key hard skills (must-have / preferred, high importance first).
- News queries quote the term AND add an OR group of context words. A bare word that is
  also an ordinary name drifts: "Snowflake" returned a zoo's polar bear and "Stripe"
  returned obituaries; `"Stripe" (payments OR fintech OR company)` and
  `"Snowflake" (data OR cloud OR AI)` were on topic.
- Skill news uses the job's OTHER skills as context (`"Python" (data OR "Apache Spark"
  OR Snowflake)`). Generic context (`industry OR trends`) let "React" match "leaders react
  to ..." and "Python" a shoe print; the co-skills were better on 6 of 7 jobs. Words that
  are also common verbs ("React") stay noisy: that needs the LLM re-rank (follow-up).
- News items whose title lacks the quoted term are dropped later (`must_contain`); the
  match is case-sensitive when the term has capitals, so "react to" no longer matches.
- A skill that is also an everyday word ("Python", "React", "Java": an animal, a verb, an
  island) must ALSO have another of the job's skills or a role word in the headline
  (`also_one_of`). Live run before this rule: "React" -> 3 sports headlines ("Fans
  React ..."), "Python" -> a snake at the Taj Mahal. The words come from a short curated
  list (`AMBIGUOUS_TERMS`): a "plain word" regex also caught brands such as Salesforce,
  whose 65 results were all on topic but none named a co-skill. The LLM re-rank
  (follow-up) replaces this list.
- Skill news context is the role, not the company's industry: `"Python" (payments ...)`
  pulled fintech news instead of Python news.
- Results keep Google's relevance order (`when:30d` already makes them recent); sorting
  newest-first put the sports headlines on top.
- Google News answers 429 after ~20 quick searches: few news queries per job, cached.
- YouTube queries ask for interview questions: the material is for interview preparation.
- Skill news only for named tools (`news_worthy`): business phrases drew unrelated news.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

Provider = Literal["youtube", "google_news"]
Section = Literal["company", "skill", "role"]

MAX_TOPICS = 4
MIN_SKILL_TOPICS = 2  # fewer hard skills than this: experience areas fill in
# Experience values that are durations or levels, not something to search for.
_NOT_A_TOPIC = re.compile(r"\d|\byears?\b|\bexperience\b", re.I)
# One search every job shares (cached once for all): the HR / behavioural round.
HR_TOPIC = "HR interview"
NEWS_TOPICS = 2  # skill news only for the top topics: the rest is mostly noise
TOPIC_MAX_CHARS = 40
COMPANY_NEWS_DAYS = 180
# The company's key results, one news search per theme. The theme words also pin an
# ambiguous name to the company ("Stripe" + earnings/acquires -> Stripe the company).
# Live (2026-11-24, Salesforce / Stripe / Infosys): ~25 of the top 27 headlines were
# results, launches, acquisitions or CEO changes.
COMPANY_THEMES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Finances & funding", ("revenue", "earnings", "funding", "profit", "valuation", "IPO")),
    ("Launches & products", ("launches", "unveils", "announces", "introduces", "product")),
    (
        "Leadership & strategy",
        ("CEO", "acquires", "acquisition", "layoffs", "partnership", "strategy"),
    ),
)
SKILL_NEWS_DAYS = 30

_OPERATOR_ORDER = {"must_have": 0, "preferred": 1}
# Seniority and filler words: not useful as context for a news search.
_TITLE_NOISE = {
    "senior", "sr", "junior", "jr", "lead", "principal", "staff", "head", "of", "chief",
    "associate", "intern", "trainee", "i", "ii", "iii", "iv", "the", "and", "a", "an",
    "remote", "hybrid", "contract", "full", "time", "part", "manager", "specialist",
    "engineer", "developer", "executive", "officer", "analyst", "consultant",
}  # fmt: skip
_WORD = re.compile(r"[a-z][a-z0-9+#.]*")
_QUOTE = re.compile(r'["“”]')


@dataclass(frozen=True)
class PrepQuery:
    provider: Provider
    section: Section
    topic: str  # what the result is about: a skill, the company, or the role title
    query: str  # exactly what is sent to the provider
    recency_days: int | None = None  # news: only items newer than this
    must_contain: str | None = None  # news: drop items whose title lacks this
    also_one_of: tuple[str, ...] = ()  # news: ...and, if set, lacks all of these


# Skills / tools whose name is also an everyday word, animal, place, person or brand.
AMBIGUOUS_TERMS = frozenset({
    "python", "react", "java", "go", "rust", "swift", "ruby", "spring", "flask", "express",
    "ember", "spark", "snowflake", "oracle", "shell", "excel", "word", "access", "pandas",
    "jest", "mocha", "elixir", "crystal", "julia", "dart", "chef", "puppet", "jenkins",
    "mercury", "salt", "mode", "notion", "slack", "teams", "zoom", "sketch", "outlook",
    "sage", "square", "stripe", "segment", "heap", "keras", "torch", "storm",
    "hive", "pig", "flink", "beam", "airflow", "dagster", "prefect", "looker", "tableau",
    "power", "c", "r", "scala", "kotlin", "groovy", "perl", "lua", "nim", "zig", "solid",
    "remix", "next", "nuxt", "svelte", "vue", "angular", "backbone", "meteor", "phoenix",
    "rails", "laravel", "django", "fastapi", "gin", "echo", "fiber", "redis", "mongo",
    "cassandra", "kafka", "pulsar", "nats", "consul", "vault", "nomad", "helm", "argo",
    "flux", "istio", "envoy", "linkerd", "falcon", "sentry", "grafana", "prometheus",
    "jira", "confluence", "asana", "monday", "trello", "figma", "canva", "marketo",
    "workday", "gusto", "rippling", "netsuite", "quickbooks", "xero", "epic", "cerner",
})  # fmt: skip


def news_worthy(topic: str) -> bool:
    """Skill news only for a named tool or technology ("SQL", "Apache Spark", "Salesforce").
    Live check 2026-11-27, 38 stored headlines: named tools 29 of 29 on topic; business
    phrases 0 of 9 useful ("consumer insights" -> a toenail-fungus review, "P&L" -> a
    railway strike, "management consulting" -> market-size reports). A business phrase is
    lower case ("retail sales") or an abbreviation with "&" ("P&L")."""
    return any(ch.isupper() for ch in topic) and "&" not in topic


def is_ambiguous(term: str) -> bool:
    """'Python', 'React', 'Go': the bare word also means something else in the news."""
    return term.casefold() in AMBIGUOUS_TERMS


def clean_title(title: str) -> str:
    """'Software Engineer, Backend (Remote) - Acme | Careers' -> 'Software Engineer'."""
    title = re.split(r"\s+[-\u2013\u2014|]\s+|[,(\[]", title, maxsplit=1)[0]
    return " ".join(title.split())[:80]


def _clean_term(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    term = " ".join(_QUOTE.sub("", value).split())
    return term if 0 < len(term) <= TOPIC_MAX_CHARS else ""


def pick_topics(criteria: Iterable[Mapping[str, Any]], limit: int = MAX_TOPICS) -> list[str]:
    """The job's key hard skills, most important first, as short search terms. Jobs that
    list few hard skills (sales, marketing, management trainee roles) also get their key
    experience areas ("channel sales", "trade marketing"): without them an MBA role got no
    skill videos at all (live check, 2026-11-27)."""
    criteria = list(criteria)
    usable = [c for c in criteria if c.get("operator") in _OPERATOR_ORDER]
    candidates = [c for c in usable if c.get("attribute") == "hard_skills"]
    if len(candidates) < MIN_SKILL_TOPICS:
        candidates += [c for c in usable if c.get("attribute") == "experience"]
    # Stable sort: JD order is kept within the same importance and operator.
    candidates.sort(
        key=lambda c: (
            c.get("attribute") != "hard_skills",
            c.get("importance") != "high",
            _OPERATOR_ORDER[c["operator"]],
        )
    )
    topics: list[str] = []
    seen: set[str] = set()
    for criterion in candidates:
        values = [v for v in criterion.get("values") or [] if not _NOT_A_TOPIC.search(str(v))]
        term = _clean_term(values[0] if values else "") or (
            "" if criterion.get("attribute") == "experience" else _clean_term(criterion.get("name"))
        )
        if term and term.casefold() not in seen:
            seen.add(term.casefold())
            topics.append(term)
        if len(topics) == limit:
            break
    return topics


def context_words(title: str) -> list[str]:
    """Words from the role title that pin a skill's news to the job's world."""
    source = clean_title(title)
    words = [w for w in _WORD.findall(source.lower()) if w not in _TITLE_NOISE]
    return list(dict.fromkeys(words))[:2]


def _phrase(term: str) -> str:
    return f'"{term}"' if " " in term else term


def _or_group(words: Iterable[str]) -> str:
    return "(" + " OR ".join(_phrase(w) for w in words) + ")"


def title_mentions(title: str, term: str) -> bool:
    """Whole-word match; case-sensitive when the term has capitals ("React" != "react")."""
    flags = 0 if any(ch.isupper() for ch in term) else re.IGNORECASE
    pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
    return re.search(pattern, title, flags) is not None


def title_matches(title: str, query: "PrepQuery") -> bool:
    if query.must_contain and not title_mentions(title, query.must_contain):
        return False
    if query.also_one_of:
        # Context words match in any case: "Data" in a headline is the same as "data".
        lowered = title.lower()
        return any(title_mentions(lowered, w.lower()) for w in query.also_one_of)
    return True


def build_queries(
    *,
    title: str,
    criteria: Iterable[Mapping[str, Any]],
    company: str | None,
) -> list[PrepQuery]:
    topics = pick_topics(criteria)
    role = clean_title(title)
    queries: list[PrepQuery] = []

    if role:
        queries.append(PrepQuery("youtube", "role", role, f"{role} interview questions"))
    for topic in topics:
        queries.append(PrepQuery("youtube", "skill", topic, f"{topic} interview questions"))
    queries.append(PrepQuery("youtube", "skill", HR_TOPIC, "HR interview questions and answers"))

    company = _clean_term(company or "")
    if company:
        # How this company interviews: the most asked-for prep in campus placements. Shown
        # with the role videos; the title must name the company and be about interviews.
        queries.append(
            PrepQuery("youtube", "role", f"{company} interview", f"{company} interview experience")
        )
    if company:
        for theme, theme_words in COMPANY_THEMES:
            queries.append(
                PrepQuery(
                    "google_news",
                    "company",
                    theme,  # the topic of a company item is its theme
                    f'"{company}" {_or_group(theme_words)}',
                    recency_days=COMPANY_NEWS_DAYS,
                    must_contain=company,
                )
            )
    context = context_words(title)
    for topic in [t for t in topics if news_worthy(t)][:NEWS_TOPICS]:
        others = [t for t in topics if t != topic][:3]
        words = [w for w in context if w.casefold() not in topic.casefold()]
        group = _or_group([*words, *others] or ["industry", "trends"])
        queries.append(
            PrepQuery(
                "google_news",
                "skill",
                topic,
                f'"{topic}" {group}',
                recency_days=SKILL_NEWS_DAYS,
                must_contain=topic,
                also_one_of=tuple([*words, *others]) if is_ambiguous(topic) else (),
            )
        )
    # One search per (source, text): a role titled like a skill ("Salesforce") would
    # otherwise search the same thing twice and store the same results twice.
    seen: set[tuple[str, str]] = set()
    unique: list[PrepQuery] = []
    for query in queries:
        if (query.provider, query.query) not in seen:
            seen.add((query.provider, query.query))
            unique.append(query)
    return unique
