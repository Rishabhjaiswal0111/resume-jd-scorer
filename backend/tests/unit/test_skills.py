"""Named skills (app/openings/skills.py): what a text names, and the fit measure."""

from app.openings import skills


def test_named_tells_look_alike_words_apart() -> None:
    text = "JavaScript and Node.js; C++ and C#; Go developer; RESTful APIs; we rest on Fridays"
    found = skills.named(text)
    assert {"JavaScript", "Node.js", "C++", "C#/.NET", "Go", "REST APIs"} <= found
    assert "Java" not in found  # "JavaScript" is not Java
    assert skills.named("Let's go to the office; trusted brand") == set()
    assert skills.named("Ruby on Rails, PostgreSQL") == {"Ruby", "Rails", "PostgreSQL"}


def test_a_skill_in_the_title_outweighs_mentions_in_the_text() -> None:
    w = skills.weights("Senior Java Developer", "Java, Java, Java, Java and some Python")
    assert w == {"Java": skills.TEXT_CAP + skills.TITLE_WEIGHT, "Python": 1}


def test_fit_damps_jobs_that_name_few_skills_and_lists_what_is_missing() -> None:
    mine = {"Python", "PostgreSQL", "AWS", "Django"}
    rich = skills.fit(mine, {"Python": 8, "PostgreSQL": 3, "AWS": 3, "Kafka": 1})
    thin = skills.fit(mine, {"SQL": 1})
    java = skills.fit(mine, {"Java": 8, "Spring": 3, "AWS": 2})
    assert rich and thin and java
    assert rich.label == "many" and rich.missing == ["Kafka"]
    assert thin.label == "few"  # one named skill says little
    assert java.label == "few" and java.missing == ["Java", "Spring"]
    assert skills.fit(mine, {}) is None and skills.fit(mine, None) is None
