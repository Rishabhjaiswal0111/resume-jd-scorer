"""Rubric schemas (PLAN.md §7.1). Produced by the JD-parse LLM call."""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Attribute = Literal["hard_skills", "soft_skills", "experience", "education", "location", "other"]
Operator = Literal["must_have", "preferred", "nice_to_have", "must_avoid", "may_avoid"]
Importance = Literal["high", "normal"]

OPERATORS: tuple[Operator, ...] = (
    "must_have",
    "preferred",
    "nice_to_have",
    "must_avoid",
    "may_avoid",
)

KEY_PATTERN = r"^c_[a-z0-9_]{1,60}$"
KEY_MAX = 62
NAME_MAX = 120
TITLE_MAX = 200
COMPANY_MAX = 120  # same limits as the recruiter's edit form (schemas/prep.py)
INDUSTRY_MAX = 60
# Operators a knock-out can sit on: a failed must-have, or a present must-avoid red flag.
KNOCKOUT_OPERATORS: frozenset[str] = frozenset({"must_have", "must_avoid"})

_NOT_KEY_CHAR = re.compile(r"[^a-z0-9_]+")


def normalize_key(value: Any) -> Any:
    """ "c_Python-APIs" -> "c_python_apis", "python" -> "c_python". The LLM never sees the
    key pattern (strict-schema providers ignore `pattern`), so small slips are fixed here
    instead of costing a repair call. Valid keys are returned unchanged."""
    if not isinstance(value, str):
        return value
    if len(value) <= KEY_MAX and re.fullmatch(KEY_PATTERN, value):
        # Stored rubrics are re-validated on every score and replay: a valid key must
        # come back byte-identical or it stops matching its stored evaluation.
        return value
    slug = _NOT_KEY_CHAR.sub("_", value.strip().lower()).strip("_")
    slug = re.sub(r"_{2,}", "_", slug)
    if not slug.startswith("c_"):
        slug = f"c_{slug}"
    return slug[:KEY_MAX].rstrip("_")


def _clip(value: Any, limit: int) -> Any:
    return value.strip()[:limit].rstrip() if isinstance(value, str) else value


class Criterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=KEY_PATTERN, description="snake_case id starting with c_")
    name: str = Field(min_length=1, max_length=NAME_MAX)
    attribute: Attribute
    operator: Operator
    importance: Importance
    values: list[str] = Field(description="concrete skills/values the criterion looks for")
    source_excerpt: str = Field(description="verbatim JD text this criterion came from")
    # jd_parse.v2+. Defaults keep v1 rubrics (stored without these fields) valid.
    knockout: bool = Field(
        default=False,
        description="true only for dealbreakers: work authorization, a mandatory license, "
        "a non-negotiable location or 'do not apply unless' conditions",
    )
    verify_in_screening: bool = Field(
        default=False,
        description="true when resumes rarely state it (relocation, notice period, salary, "
        "work authorization, travel): a silent resume means 'ask', not 'fail'",
    )
    group: str = Field(
        default="",
        description="short snake_case theme shared by criteria that test the same underlying "
        "experience (e.g. 'ecommerce_payments'); empty string if none",
    )

    @field_validator("key", mode="before")
    @classmethod
    def _key(cls, value: Any) -> Any:
        return normalize_key(value)

    @field_validator("name", mode="before")
    @classmethod
    def _name(cls, value: Any) -> Any:
        return _clip(value, NAME_MAX)


class RubricOutput(BaseModel):
    """What the JD-parse call must return."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=TITLE_MAX)
    role_summary: str = Field(min_length=1, description="2-3 sentences: what the role does")
    core_requirement: str = Field(
        min_length=1, description="the single capability the role cannot do without"
    )
    criteria: list[Criterion]
    # jd_parse.v4+. Defaults keep v1-v3 rubrics valid.
    company: str = Field(
        default="",
        description="the hiring company's name exactly as the JD states it; empty string if "
        "the JD does not name it (do not guess a recruiting agency's client)",
    )
    industry: str = Field(
        default="",
        description="the company's industry in 1-3 lowercase words (e.g. 'payments', "
        "'healthcare', 'online education'); empty string if unclear",
    )

    @field_validator("company", mode="before")
    @classmethod
    def _company(cls, value: Any) -> Any:
        return _clip(value, COMPANY_MAX)

    @field_validator("industry", mode="before")
    @classmethod
    def _industry(cls, value: Any) -> Any:
        return _clip(value, INDUSTRY_MAX)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, value: Any) -> Any:
        return _clip(value, TITLE_MAX)
