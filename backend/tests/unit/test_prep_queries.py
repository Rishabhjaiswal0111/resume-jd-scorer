"""Rubric -> prep search queries (pure rules, docs/adr/0008)."""

from typing import Any

from app.prep.queries import (
    build_queries,
    clean_title,
    is_ambiguous,
    pick_topics,
    title_matches,
    title_mentions,
)


def crit(values: list[str], *, op: str = "must_have", imp: str = "normal", **kw: Any) -> dict:
    return {
        "attribute": kw.get("attribute", "hard_skills"),
        "operator": op,
        "importance": imp,
        "values": values,
        "name": kw.get("name", values[0] if values else "x"),
    }


# Real topics of the demo "Senior Data Engineer" rubric (dev DB, 2026-11-24).
DATA_ENG = [
    crit(["5+ years"], attribute="experience"),
    crit(["Python", "SQL"], imp="high"),
    crit(["Apache Spark"], imp="high"),
    crit(["Apache Airflow"]),
    crit(["Snowflake"], op="preferred"),
    crit(["Kafka"], op="nice_to_have"),
    crit(["English"], attribute="soft_skills"),
]


def test_topics_are_key_hard_skills_most_important_first() -> None:
    assert pick_topics(DATA_ENG) == ["Python", "Apache Spark", "Apache Airflow", "Snowflake"]
    # preferred after must_have at the same importance; nice-to-haves never
    assert pick_topics([crit(["Go"], op="preferred"), crit(["C"])]) == ["C", "Go"]


def test_topics_dedupe_fall_back_to_name_and_skip_unusable_values() -> None:
    criteria = [
        crit(["python"], imp="high"),
        crit(["Python"]),  # duplicate in another case
        crit([], name="Kubernetes"),  # no values: use the name
        crit(["x" * 60], name="y" * 60),  # too long to be a search term
        crit(['"Terraform"']),  # quotes would break the query
    ]
    assert pick_topics(criteria) == ["python", "Kubernetes", "Terraform"]


def test_clean_title_drops_location_team_and_board_text() -> None:
    assert clean_title("Software Engineer, Backend (Remote) - Acme | Careers") == (
        "Software Engineer"
    )
    assert clean_title("Senior Data Engineer") == "Senior Data Engineer"


def test_queries_for_a_job_with_a_company() -> None:
    queries = build_queries(title="Senior Data Engineer", criteria=DATA_ENG, company="Stripe")
    videos = [q.query for q in queries if q.provider == "youtube"]
    assert videos == [
        "Senior Data Engineer interview questions",
        "Python interview questions",
        "Apache Spark interview questions",
        "Apache Airflow interview questions",
        "Snowflake interview questions",
        "HR interview questions and answers",  # shared by every job (cached once)
        "Stripe interview experience",  # how this company interviews
    ]
    company = [q for q in queries if q.section == "company"]
    # Key results by theme; theme words also pin an ambiguous name to the company.
    assert [(q.topic, q.query) for q in company] == [
        (
            "Finances & funding",
            '"Stripe" (revenue OR earnings OR funding OR profit OR valuation OR IPO)',
        ),
        (
            "Launches & products",
            '"Stripe" (launches OR unveils OR announces OR introduces OR product)',
        ),
        (
            "Leadership & strategy",
            '"Stripe" (CEO OR acquires OR acquisition OR layoffs OR partnership OR strategy)',
        ),
    ]
    assert all(q.recency_days == 180 and q.must_contain == "Stripe" for q in company)
    news = {q.topic: q for q in queries if q.provider == "google_news" and q.section == "skill"}
    assert list(news) == ["Python", "Apache Spark"]  # top 2 skills
    # Skill news: role words + the job's other skills.
    assert news["Python"].query == (
        '"Python" (data OR "Apache Spark" OR "Apache Airflow" OR Snowflake)'
    )
    assert "payments" not in news["Apache Spark"].query
    # "Python" is also a snake: its headline must also name a co-skill or role word.
    assert news["Python"].also_one_of == ("data", "Apache Spark", "Apache Airflow", "Snowflake")
    assert news["Apache Spark"].also_one_of == ()


def test_no_company_means_no_company_news_and_no_skills_means_role_videos_only() -> None:
    queries = build_queries(title="Teacher", criteria=[], company=None)
    assert [(q.provider, q.section, q.query) for q in queries] == [
        ("youtube", "role", "Teacher interview questions"),
        ("youtube", "skill", "HR interview questions and answers"),
    ]


def test_ambiguous_terms_are_everyday_words_not_brands() -> None:
    assert is_ambiguous("Python") and is_ambiguous("React") and is_ambiguous("go")
    # Live data: all 65 "Salesforce" headlines were on topic; a regex flagged it wrongly.
    for distinctive in ("Salesforce", "Kubernetes", "TypeScript", "Apache Spark", "C++"):
        assert not is_ambiguous(distinctive)


def test_title_match_is_case_sensitive_for_capitalised_terms() -> None:
    assert title_mentions("React with TypeScript: Best Practices", "React")
    assert not title_mentions("Industry leaders react to rollbacks", "React")
    assert not title_mentions("Reactive streams", "React")  # whole words only
    assert title_mentions("Using NODE.js", "node.js")  # lower-case term: any case


def test_ambiguous_skill_needs_a_context_word_in_the_headline() -> None:
    [query] = [
        q
        for q in build_queries(
            title="Senior Frontend Engineer",
            criteria=[crit(["React"], imp="high"), crit(["TypeScript"]), crit(["HTML"])],
            company=None,
        )
        if q.provider == "google_news" and q.topic == "React"
    ]
    # Real headlines from the live run (2026-11-24).
    assert title_matches("React with TypeScript: Best Practices", query)
    assert title_matches("How to Fix Missing Accordion Content in Prerendered React HTML", query)
    assert not title_matches("Fans React As Mets Reportedly Extend 22-Year-Old Outfielder", query)
    assert not title_matches("Chiefs React to Patrick Mahomes' Nickelodeon Award", query)


def test_a_role_titled_like_a_skill_is_searched_once() -> None:
    queries = build_queries(title="Salesforce", criteria=[crit(["Salesforce"])], company=None)
    texts = [(q.provider, q.query) for q in queries]
    assert texts.count(("youtube", "Salesforce interview questions")) == 1


# The live "Management Trainee - Sales (MBA 2027)" rubric (2026-11-26): no hard skills, so
# v2 searched no skill videos at all.
def _criterion(attribute: str, operator: str, importance: str, name: str, *values: str) -> dict:
    return {
        "attribute": attribute,
        "operator": operator,
        "importance": importance,
        "name": name,
        "values": list(values),
    }


SALES_MT = [
    _criterion("education", "must_have", "high", "MBA / PGDM degree", "MBA", "PGDM"),
    _criterion(
        "experience",
        "preferred",
        "normal",
        "Retail sales / trade marketing exposure",
        "retail sales",
        "trade marketing",
    ),
    _criterion(
        "experience",
        "preferred",
        "normal",
        "Dealer / territory and target management",
        "dealer management",
        "channel sales",
    ),
    _criterion(
        "experience", "must_have", "high", "3+ years in sales", "3+ years", "sales experience"
    ),
    _criterion("soft_skills", "preferred", "normal", "Leading a team", "team leadership"),
]


def test_roles_without_hard_skills_search_their_experience_areas() -> None:
    assert pick_topics(SALES_MT) == ["retail sales", "dealer management"]
    queries = build_queries(
        title="Management Trainee - Sales", criteria=SALES_MT, company="Asian Paints"
    )
    videos = [(q.section, q.topic, q.query) for q in queries if q.provider == "youtube"]
    assert videos == [
        ("role", "Management Trainee", "Management Trainee interview questions"),
        ("skill", "retail sales", "retail sales interview questions"),
        ("skill", "dealer management", "dealer management interview questions"),
        ("skill", "HR interview", "HR interview questions and answers"),
        ("role", "Asian Paints interview", "Asian Paints interview experience"),
    ]


def test_hard_skills_come_first_and_experience_only_fills_in() -> None:
    assert pick_topics(DATA_ENG) == ["Python", "Apache Spark", "Apache Airflow", "Snowflake"]


def test_skill_news_only_for_named_tools() -> None:
    """Live check: business phrases drew unrelated news (docs/adr/0010, 2026-11-27)."""
    from app.prep.queries import news_worthy

    for tool in ("SQL", "Apache Spark", "Salesforce", "Kubernetes", "TypeScript"):
        assert news_worthy(tool), tool
    for phrase in ("consumer insights", "management consulting", "retail sales", "P&L"):
        assert not news_worthy(phrase), phrase
