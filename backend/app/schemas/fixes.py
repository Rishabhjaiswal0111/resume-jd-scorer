"""Resume fixes for one job (docs/adr/0019): for each requirement the resume misses or
only partly shows, what to add, where, and only if it is true."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FixStatus = Literal["none", "queued", "generating", "ready", "failed"]


class ResumeFixDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criterion_key: str
    suggestion: str = Field(description="at most 35 words: the resume line to add or rewrite")
    place: str = Field(description="at most 15 words: where in the resume it goes")
    only_if: str = Field(description="at most 20 words: what must be true to add it")


class ResumeFixOutput(BaseModel):
    """What the call must return: one fix per requirement key given."""

    model_config = ConfigDict(extra="forbid")

    fixes: list[ResumeFixDraft]


class ResumeFix(BaseModel):
    key: str
    requirement: str
    outcome: Literal["missing", "partly", "unclear"]
    suggestion: str
    place: str
    only_if: str


class ResumeFixesView(BaseModel):
    status: FixStatus
    fixes: list[ResumeFix]  # the key requirements first
    locked: int = 0  # more fixes on Standard
    message: str | None = None  # why it failed, in candidate words
