"""Rubric -> likely interview questions, one per requirement (docs/adr/0016).

One LLM call per rubric, shared by every candidate of the job. The output is checked in
code: a question must name a requirement that was asked for (unknown or repeated keys are
dropped and counted), and answer points are trimmed to at most three non-empty lines.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.errors import LLMInvalidOutputError, ValidationFailedError
from app.core.logging import get_logger
from app.llm.client import LLMClient, LLMResult, llm_json_schema
from app.llm.prompts import load_prompt, render
from app.pipeline.untrusted import fence
from app.schemas.practice import PracticeOutput
from app.schemas.rubric import Criterion

log = get_logger(__name__)

PROMPT_VERSION = "practice.v1"

# Logistics a recruiter simply asks about (location, notice period, authorization) and
# things to avoid are not worth rehearsing: no question for them.
_PRACTISED_ATTRIBUTES = {"hard_skills", "soft_skills", "experience", "education", "other"}
_AVOID = {"must_avoid", "may_avoid"}
_MAX_POINTS = 3


def eligible(criteria: Sequence[Criterion]) -> list[Criterion]:
    return [
        c
        for c in criteria
        if c.attribute in _PRACTISED_ATTRIBUTES
        and not c.verify_in_screening
        and c.operator not in _AVOID
    ]


def practice_schema(keys: Sequence[str]) -> dict[str, Any]:
    """Strict schema with `criterion_key` restricted to the keys asked for."""
    schema = llm_json_schema(PracticeOutput)
    item = schema["properties"]["questions"]["items"]
    if "$ref" in item:  # a referenced definition: restrict it there
        name = item["$ref"].rsplit("/", 1)[-1]
        item = schema["$defs"][name]
    item["properties"]["criterion_key"]["enum"] = list(keys)
    return schema


def requirements_text(criteria: Sequence[Criterion]) -> str:
    lines: list[str] = []
    for n, c in enumerate(criteria, 1):
        lines.append(f"{n}. key: {c.key}")
        lines.append(f"   name: {c.name}")
        if c.values:
            lines.append(f"   looks for: {', '.join(c.values)}")
        lines.append(f"   from the job description: {json.dumps(c.source_excerpt)}")
    return "\n".join(lines)


@dataclass
class Questions:
    questions: list[dict[str, Any]]  # [{key, criterion_key, question, good_answer}]
    call_ids: list[UUID] = field(default_factory=list)
    dropped: int = 0  # unknown or repeated keys, empty questions
    missing: list[str] = field(default_factory=list)  # requirements left without a question


def clean(output: PracticeOutput, keys: Sequence[str]) -> Questions:
    wanted = set(keys)
    by_key: dict[str, dict[str, Any]] = {}
    dropped = 0
    for q in output.questions:
        text = " ".join(q.question.split())
        points = [" ".join(p.split()) for p in q.good_answer]
        points = [p for p in points if p][:_MAX_POINTS]
        if q.criterion_key not in wanted or q.criterion_key in by_key or not text:
            dropped += 1
            continue
        by_key[q.criterion_key] = {
            "key": q.criterion_key,
            "criterion_key": q.criterion_key,
            "question": text,
            "good_answer": points,
        }
    return Questions(
        questions=[by_key[k] for k in keys if k in by_key],  # rubric order
        dropped=dropped,
        missing=[k for k in keys if k not in by_key],
    )


async def write_questions(
    client: LLMClient,
    *,
    title: str,
    role_summary: str,
    criteria: Sequence[Criterion],
    rubric_id: UUID | None = None,
    model: str | None = None,
) -> Questions:
    chosen = eligible(criteria)
    if not chosen:
        raise ValidationFailedError(
            "This job has no requirements to practise", code="PRACTICE_NOTHING_TO_ASK"
        )
    keys = [c.key for c in chosen]
    prompt = load_prompt(PROMPT_VERSION)
    messages = [
        {"role": "system", "content": prompt.system},
        {
            "role": "user",
            "content": render(
                prompt.user,
                {
                    "title": fence(title, "job"),
                    "role_summary": fence(role_summary, "job"),
                    "requirements": fence(requirements_text(chosen), "requirements"),
                },
            ),
        },
    ]
    schema = practice_schema(keys)

    async def call(purpose: str, msgs: list[dict[str, str]]) -> LLMResult[PracticeOutput]:
        return await client.complete_json(
            purpose=purpose,
            prompt_version=PROMPT_VERSION,
            messages=msgs,
            output_model=PracticeOutput,
            schema_name="practice",
            schema=schema,
            model=model,
            rubric_id=rubric_id,
        )

    call_ids: list[UUID] = []
    try:
        result = await call("practice", messages)
    except LLMInvalidOutputError as error:
        call_ids.append(UUID(error.details["call_id"]))
        if prompt.repair is None:
            raise RuntimeError(f"{PROMPT_VERSION} has no '## repair' section") from error
        log.warning("practice_repair", errors=str(error.details.get("errors", ""))[:300])
        repair = render(prompt.repair, {"errors": str(error.details.get("errors", ""))[:1500]})
        result = await call(
            "repair",
            [
                *messages,
                {"role": "assistant", "content": error.raw_text or ""},
                {"role": "user", "content": repair},
            ],
        )
    call_ids.append(result.call_id)
    out = clean(result.value, keys)
    out.call_ids = call_ids
    if out.dropped or out.missing:
        log.warning("practice_questions_checked", dropped=out.dropped, missing=out.missing)
    return out
