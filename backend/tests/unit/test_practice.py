"""Practice questions (docs/adr/0016): what gets a question, and the checks on the output."""

import json
from pathlib import Path
from typing import Any

from app.pipeline.practice import clean, eligible, practice_schema, requirements_text
from app.schemas.practice import PracticeOutput, PracticeQuestionDraft
from app.schemas.rubric import Criterion
from app.services.practice_service import general_questions

RUBRIC = json.loads(
    (
        Path(__file__).parents[1] / "fixtures" / "llm" / "synthetic_jd_backend.rubric.json"
    ).read_text()
)
CRITERIA = [Criterion.model_validate(c) for c in RUBRIC["criteria"]]


def q(key: str, text: str = "Tell me about it.", points: list[str] | None = None) -> Any:
    return PracticeQuestionDraft(
        criterion_key=key, question=text, good_answer=points or ["One", "Two"]
    )


def test_logistics_and_things_to_avoid_get_no_question() -> None:
    keys = [c.key for c in eligible(CRITERIA)]
    assert "c_frontend_only" not in keys  # must_avoid
    assert keys == [c.key for c in CRITERIA if c.key != "c_frontend_only"]
    location = CRITERIA[0].model_copy(update={"key": "c_city", "attribute": "location"})
    notice = CRITERIA[1].model_copy(update={"key": "c_notice", "verify_in_screening": True})
    soft = CRITERIA[2].model_copy(update={"key": "c_meh", "operator": "may_avoid"})
    assert eligible([location, notice, soft]) == []


def test_unknown_repeated_and_empty_questions_are_dropped_in_rubric_order() -> None:
    keys = ["c_a", "c_b", "c_c"]
    out = clean(
        PracticeOutput(
            questions=[
                q("c_b", "  Second\n question?  ", ["  x  ", "", "y", "z", "w"]),
                q("c_a"),
                q("c_a", "A repeat"),  # repeated key
                q("c_zz"),  # not asked for
                q("c_c", "   "),  # empty
            ]
        ),
        keys,
    )
    assert [x["key"] for x in out.questions] == ["c_a", "c_b"]
    assert out.questions[1]["question"] == "Second question?"
    assert out.questions[1]["good_answer"] == ["x", "y", "z"]  # blanks gone, at most three
    assert out.dropped == 3 and out.missing == ["c_c"]


def test_schema_only_accepts_the_keys_asked_for() -> None:
    schema = practice_schema(["c_a", "c_b"])
    item = schema["properties"]["questions"]["items"]
    assert item["properties"]["criterion_key"]["enum"] == ["c_a", "c_b"]
    assert item["additionalProperties"] is False


def test_requirements_text_carries_the_jd_excerpt() -> None:
    text = requirements_text(CRITERIA[:2])
    assert f"key: {CRITERIA[0].key}" in text and "2. key:" in text
    assert json.dumps(CRITERIA[1].source_excerpt) in text


def test_general_questions_name_the_company_when_known() -> None:
    assert general_questions("Acme")[1].question == "Why do you want to join Acme?"
    assert general_questions(None)[1].question == "Why do you want this role?"
    assert [g.key for g in general_questions("  ")] == ["q_intro", "q_why_company"]
