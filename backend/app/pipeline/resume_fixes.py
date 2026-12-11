"""A scored match -> resume fixes for its gaps (docs/adr/0019).

One LLM call per scoring run (one resume against one job), made only when the student
opens Fixes. Input: the requirements the resume misses or only partly shows (from the
stored evaluation), and the resume with names, emails and phone numbers redacted, as for
scoring. The output is checked in code: a fix must name a requirement that was asked for
(unknown or repeated keys are dropped and counted), and text is tidied and trimmed.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.core.errors import LLMInvalidOutputError
from app.core.logging import get_logger
from app.llm.client import LLMClient, LLMResult, llm_json_schema
from app.llm.prompts import load_prompt, render
from app.pipeline.untrusted import fence
from app.schemas.fixes import ResumeFixOutput

log = get_logger(__name__)

PROMPT_VERSION = "resume_fixes.v1"

# Requirements a resume can show (not logistics a recruiter asks about, not things to avoid).
_FIXABLE_ATTRIBUTES = {"hard_skills", "soft_skills", "experience", "education", "other"}
_AVOID = {"must_avoid", "may_avoid"}
# The engine's outcomes where the resume doesn't (fully) show the requirement.
GAP_OUTCOMES = {"Fail": "missing", "Partial Pass": "partly", "Unknown": "unclear"}
_MAX = {"suggestion": 400, "place": 160, "only_if": 200}


@dataclass(frozen=True)
class Gap:
    key: str
    name: str
    values: list[str]
    excerpt: str
    shows: str  # what the resume shows now (the evaluation's candidate_value)
    outcome: str  # missing | partly | unclear
    importance: str


def gaps(criteria: Sequence[dict[str, Any]], results: dict[str, Any]) -> list[Gap]:
    """The rubric's fixable criteria whose result isn't met, key requirements first."""
    out: list[Gap] = []
    for c in criteria:
        result = results.get(str(c.get("key")))
        if result is None or result.outcome not in GAP_OUTCOMES:
            continue
        if c.get("attribute") not in _FIXABLE_ATTRIBUTES or c.get("operator") in _AVOID:
            continue
        if c.get("verify_in_screening"):
            continue
        out.append(
            Gap(
                key=str(c["key"]),
                name=str(c.get("name") or c["key"]),
                values=[str(v) for v in c.get("values") or []],
                excerpt=str(c.get("source_excerpt") or ""),
                shows=str(result.candidate_value or ""),
                outcome=GAP_OUTCOMES[result.outcome],
                importance=str(c.get("importance") or "normal"),
            )
        )
    out.sort(key=lambda g: 0 if g.importance == "high" else 1)
    return out


def requirements_text(items: Sequence[Gap]) -> str:
    lines: list[str] = []
    for n, g in enumerate(items, 1):
        lines.append(f"{n}. key: {g.key}")
        lines.append(f"   name: {g.name}")
        if g.values:
            lines.append(f"   looks for: {', '.join(g.values)}")
        lines.append(f"   from the job description: {json.dumps(g.excerpt)}")
        lines.append(f"   the resume shows now: {json.dumps(g.shows or 'nothing')}")
    return "\n".join(lines)


def fixes_schema(keys: Sequence[str]) -> dict[str, Any]:
    """Strict schema with `criterion_key` restricted to the keys asked for."""
    schema = llm_json_schema(ResumeFixOutput)
    item = schema["properties"]["fixes"]["items"]
    if "$ref" in item:
        name = item["$ref"].rsplit("/", 1)[-1]
        item = schema["$defs"][name]
    item["properties"]["criterion_key"]["enum"] = list(keys)
    return schema


@dataclass
class Fixes:
    fixes: list[dict[str, Any]]  # [{key, suggestion, place, only_if}] in the order asked
    call_ids: list[UUID] = field(default_factory=list)
    dropped: int = 0
    missing: list[str] = field(default_factory=list)


def _tidy(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


def clean(output: ResumeFixOutput, keys: Sequence[str]) -> Fixes:
    wanted = set(keys)
    by_key: dict[str, dict[str, Any]] = {}
    dropped = 0
    for f in output.fixes:
        suggestion = _tidy(f.suggestion, _MAX["suggestion"])
        if f.criterion_key not in wanted or f.criterion_key in by_key or not suggestion:
            dropped += 1
            continue
        by_key[f.criterion_key] = {
            "key": f.criterion_key,
            "suggestion": suggestion,
            "place": _tidy(f.place, _MAX["place"]),
            "only_if": _tidy(f.only_if, _MAX["only_if"]),
        }
    return Fixes(
        fixes=[by_key[k] for k in keys if k in by_key],
        dropped=dropped,
        missing=[k for k in keys if k not in by_key],
    )


async def write_fixes(
    client: LLMClient,
    *,
    title: str,
    items: Sequence[Gap],
    resume_text: str,
    run_id: UUID | None = None,
    model: str | None = None,
) -> Fixes:
    """One call (plus one repair if the answer is malformed). `resume_text` must be
    redacted already."""
    keys = [g.key for g in items]
    prompt = load_prompt(PROMPT_VERSION)
    messages = [
        {"role": "system", "content": prompt.system},
        {
            "role": "user",
            "content": render(
                prompt.user,
                {
                    "title": fence(title, "job"),
                    "requirements": fence(requirements_text(items), "requirements"),
                    "resume": fence(resume_text, "resume"),
                },
            ),
        },
    ]
    schema = fixes_schema(keys)

    async def call(purpose: str, msgs: list[dict[str, str]]) -> LLMResult[ResumeFixOutput]:
        return await client.complete_json(
            purpose=purpose,
            prompt_version=PROMPT_VERSION,
            messages=msgs,
            output_model=ResumeFixOutput,
            schema_name="resume_fixes",
            schema=schema,
            model=model,
            run_id=run_id,
        )

    call_ids: list[UUID] = []
    try:
        result = await call("resume_fix", messages)
    except LLMInvalidOutputError as error:
        call_ids.append(UUID(error.details["call_id"]))
        if prompt.repair is None:
            raise RuntimeError(f"{PROMPT_VERSION} has no '## repair' section") from error
        log.warning("resume_fixes_repair", errors=str(error.details.get("errors", ""))[:300])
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
        log.warning("resume_fixes_checked", dropped=out.dropped, missing=out.missing)
    return out
