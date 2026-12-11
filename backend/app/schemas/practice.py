"""Interview practice (docs/adr/0016): likely questions per job requirement.

`PracticeOutput` is what the practice LLM call returns; the rest are API shapes. The
candidate's shapes carry their own tick and notes; the team's carry counts only."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PracticeStatus = Literal["none", "queued", "generating", "ready", "failed"]
# prepare: the resume doesn't show it (missing / partly / unclear); show: it does (met);
# general: asked in most interviews (tell me about yourself, why this company).
PracticeFocus = Literal["prepare", "show", "general"]

NOTES_MAX = 4000


class PracticeQuestionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criterion_key: str
    question: str = Field(description="at most 35 words")
    good_answer: list[str] = Field(description="2-3 points, each at most 20 words")


class PracticeOutput(BaseModel):
    """What the practice call must return: one question per requirement key given."""

    model_config = ConfigDict(extra="forbid")

    questions: list[PracticeQuestionDraft]


class TeamPracticeQuestion(BaseModel):
    key: str
    question: str
    good_answer: list[str]
    requirement: str | None  # the requirement it tests; None for a general question


class TeamPractice(BaseModel):
    """What candidates of this job practise (the team sees the questions, never notes)."""

    status: PracticeStatus
    questions: list[TeamPracticeQuestion]
    shown: bool  # candidates see it (prep shown and the section not switched off)
    error_message: str | None = None  # why writing the questions failed (status "failed")


class PracticeQuestion(TeamPracticeQuestion):
    focus: PracticeFocus
    found: str | None  # what the candidate's resume shows for the requirement
    practised: bool
    notes: str | None  # private to the candidate


class PracticeView(BaseModel):
    status: PracticeStatus
    questions: list[PracticeQuestion]  # prepare first, then show, then general
    practised: int
    total: int
    # Questions the plan doesn't show (Free: the top gap questions only), and whether notes
    # can be written (docs/adr/0018).
    locked: int = 0
    notes_allowed: bool = True


class PracticeUpdate(BaseModel):
    """Only the fields sent are changed."""

    practised: bool | None = None
    notes: str | None = Field(default=None, max_length=NOTES_MAX)
