"""JD text -> validated rubric (LLM call #1, PLAN.md 1.9).

After schema validation the rubric is made internally consistent (each fix is a warning):
- duplicate keys get the next free suffix (c_x, c_x -> c_x, c_x_2; never a second c_x_2)
- `knockout` is cleared on operators where failing can't mean "ineligible" (a missed
  nice-to-have must never cap a candidate at 49 / "Not eligible")
"""

import json
from dataclasses import dataclass, field
from uuid import UUID

from app.core.errors import LLMInvalidOutputError, RubricEmptyError
from app.core.logging import get_logger
from app.llm.client import LLMClient, LLMResult
from app.llm.prompts import load_prompt, render
from app.pipeline.untrusted import fence
from app.schemas.rubric import KEY_MAX, KNOCKOUT_OPERATORS, Criterion, RubricOutput

log = get_logger(__name__)

PROMPT_VERSION = "jd_parse.v4"  # v4: + company, industry (interview-prep news)


@dataclass
class ParsedRubric:
    rubric: RubricOutput
    prompt_version: str
    call_ids: list[UUID] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _dedupe_keys(criteria: list[Criterion]) -> tuple[list[Criterion], list[str]]:
    taken = {c.key for c in criteria}
    used: set[str] = set()
    out: list[Criterion] = []
    renamed: list[str] = []
    for criterion in criteria:
        key = criterion.key
        if key in used:
            n = 2
            stem = key[: KEY_MAX - 4].rstrip("_")  # never "c_x__2": not a stable key
            while (new_key := f"{stem}_{n}") in taken | used:
                n += 1
            renamed.append(f"{key}->{new_key}")
            criterion = criterion.model_copy(update={"key": new_key})
        used.add(criterion.key)
        out.append(criterion)
    return out, renamed


def _clear_misplaced_knockouts(criteria: list[Criterion]) -> tuple[list[Criterion], list[str]]:
    cleared = [c.key for c in criteria if c.knockout and c.operator not in KNOCKOUT_OPERATORS]
    out = [c.model_copy(update={"knockout": False}) if c.key in cleared else c for c in criteria]
    return out, cleared


async def parse_jd(client: LLMClient, jd_text: str, *, model: str | None = None) -> ParsedRubric:
    prompt = load_prompt(PROMPT_VERSION)
    messages = [
        {"role": "system", "content": prompt.system},
        {
            "role": "user",
            "content": render(prompt.user, {"jd_text": fence(jd_text, "job_description")}),
        },
    ]
    call_ids: list[UUID] = []
    result: LLMResult[RubricOutput]
    try:
        result = await client.complete_json(
            purpose="jd_parse",
            prompt_version=PROMPT_VERSION,
            messages=messages,
            output_model=RubricOutput,
            schema_name="rubric",
            model=model,
        )
    except LLMInvalidOutputError as error:
        call_ids.append(UUID(error.details["call_id"]))
        if prompt.repair is None:
            raise RuntimeError(f"{PROMPT_VERSION} has no '## repair' section") from error
        log.warning("jd_parse_repair", errors=error.details.get("errors", "")[:300])
        result = await client.complete_json(
            purpose="repair",
            prompt_version=PROMPT_VERSION,
            messages=[
                *messages,
                {"role": "assistant", "content": error.raw_text or ""},
                {
                    "role": "user",
                    "content": render(
                        prompt.repair, {"errors": str(error.details.get("errors", ""))[:1500]}
                    ),
                },
            ],
            output_model=RubricOutput,
            schema_name="rubric",
            model=model,
        )
    call_ids.append(result.call_id)

    rubric = result.value
    if not rubric.criteria:
        raise RubricEmptyError("No criteria found in the job description")
    criteria, renamed = _dedupe_keys(rubric.criteria)
    criteria, cleared = _clear_misplaced_knockouts(criteria)
    warnings: list[str] = []
    if renamed:
        warnings.append(f"duplicate_criterion_keys_renamed: {json.dumps(renamed)}")
        log.warning("jd_parse_duplicate_keys", renamed=renamed)
    if cleared:
        warnings.append(f"knockout_cleared_on_non_required: {json.dumps(cleared)}")
        log.warning("jd_parse_knockout_cleared", keys=cleared)
    return ParsedRubric(
        rubric=rubric.model_copy(update={"criteria": criteria}),
        prompt_version=PROMPT_VERSION,
        call_ids=call_ids,
        warnings=warnings,
    )
