"""Interview practice (docs/adr/0016).

- One question set per rubric, written in the background by the worker (one LLM call per
  job description, shared by every candidate). No transaction is held while the model
  answers (ADR-0007).
- A candidate sees the set ordered by their own match: what their resume doesn't show
  first, then what it does, then two questions asked in almost every interview.
- A candidate's tick and notes are theirs; the team sees counts only.
"""

import time
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.call_context import calls_for
from app.core.errors import (
    AppError,
    LLMResponsePendingError,
    NotFoundError,
    ValidationFailedError,
)
from app.core.logging import get_logger
from app.core.timing import elapsed_ms
from app.db.models import (
    CriterionEvaluation,
    Job,
    JobCandidate,
    PracticeAnswer,
    PracticeSet,
    Rubric,
)
from app.llm.client import LLMClient
from app.pipeline import practice as practice_step
from app.schemas.practice import (
    PracticeQuestion,
    PracticeStatus,
    PracticeUpdate,
    PracticeView,
    TeamPractice,
    TeamPracticeQuestion,
)
from app.schemas.rubric import Criterion

log = get_logger(__name__)

SECTION = "practice"  # its switch among the job's prep sections
INTRO_KEY = "q_intro"
WHY_KEY = "q_why_company"
_PENDING_MESSAGE = "Timed out waiting for the model's answer."
# The engine's outcomes: met -> "show"; anything the resume doesn't clearly show -> "prepare".
_MET = {"Full Pass"}
# What the resume shows is worth repeating only when there is evidence ("none" / "not
# stated" otherwise).
_EVIDENCED = {"evidenced", "partial_evidence"}


# ---------------------------------------------------------------- queue and generation


async def queue(session: AsyncSession, rubric_id: UUID) -> bool:
    """Queue a question set for the rubric unless it has one. The caller commits."""
    result = await session.execute(
        insert(PracticeSet)
        .values(
            rubric_id=rubric_id,
            prompt_version=practice_step.PROMPT_VERSION,
            status="queued",
            questions=[],
        )
        .on_conflict_do_nothing(constraint="uq_practice_sets_rubric_prompt")
        .returning(PracticeSet.id)
    )
    return result.scalar_one_or_none() is not None


async def backfill(session: AsyncSession) -> int:
    """Queue a set for every parsed job's rubric that has none. Returns how many."""
    rubric_ids = (
        await session.execute(select(Job.rubric_id).where(Job.rubric_id.is_not(None)).distinct())
    ).scalars()
    queued = 0
    for rubric_id in list(rubric_ids):
        if rubric_id is not None:
            queued += await queue(session, rubric_id)
    await session.commit()
    return queued


async def claim(session: AsyncSession, stale_before: Any) -> UUID | None:
    pick = (
        select(PracticeSet.id)
        .where(
            (PracticeSet.status == "queued")
            | ((PracticeSet.status == "generating") & (PracticeSet.claimed_at < stale_before))
        )
        .order_by(PracticeSet.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    set_id = (
        await session.execute(
            update(PracticeSet)
            .where(PracticeSet.id == pick)
            .values(status="generating", claimed_at=func.now(), started_at=func.now())
            .returning(PracticeSet.id)
        )
    ).scalar_one_or_none()
    await session.commit()
    return set_id


async def generate(
    sessionmaker: async_sessionmaker[AsyncSession], client: LLMClient, set_id: UUID, model: str
) -> None:
    started = time.perf_counter()
    async with sessionmaker() as session:
        row = (
            await session.execute(
                select(PracticeSet, Rubric)
                .join(Rubric, Rubric.id == PracticeSet.rubric_id)
                .where(PracticeSet.id == set_id)
            )
        ).one_or_none()
        await session.commit()  # no transaction held while the model answers
    if row is None:
        return
    rubric: Rubric = row[1]
    values: dict[str, Any]
    try:
        with calls_for("practice", origin="worker", extra={"practice_set_id": set_id}):
            out = await practice_step.write_questions(
                client,
                title=rubric.title,
                role_summary=rubric.role_summary,
                criteria=[Criterion.model_validate(c) for c in rubric.criteria],
                rubric_id=rubric.id,
                model=model,
            )
        values = {
            "status": "ready",
            "questions": out.questions,
            "dropped": out.dropped,
            "llm_call_id": out.call_ids[-1],
            "model": model,
            "error_code": None,
            "error_message": None,
        }
    except AppError as error:
        message = _PENDING_MESSAGE if isinstance(error, LLMResponsePendingError) else error.message
        values = {"status": "failed", "error_code": error.code, "error_message": message[:2000]}
    except Exception as error:  # a bug: fail it, or it is re-claimed forever
        log.exception("practice_crashed", practice_set_id=str(set_id))
        values = {
            "status": "failed",
            "error_code": "INTERNAL_ERROR",
            "error_message": f"Internal error ({type(error).__name__})",
        }
    duration = elapsed_ms(started)
    async with sessionmaker() as session:
        await session.execute(
            update(PracticeSet)
            .where(PracticeSet.id == set_id)
            .values(**values, finished_at=func.now(), duration_ms=duration, claimed_at=None)
        )
        await session.commit()
    log.info(
        "practice_set_done",
        practice_set_id=str(set_id),
        status=values["status"],
        questions=len(values.get("questions", [])),
        duration_ms=duration,
    )


# ---------------------------------------------------------------- reading


async def _set_for(session: AsyncSession, rubric_id: UUID | None) -> PracticeSet | None:
    if rubric_id is None:
        return None
    return (
        await session.execute(
            select(PracticeSet).where(
                PracticeSet.rubric_id == rubric_id,
                PracticeSet.prompt_version == practice_step.PROMPT_VERSION,
            )
        )
    ).scalar_one_or_none()


def _status(practice_set: PracticeSet | None) -> PracticeStatus:
    return "none" if practice_set is None else practice_set.status  # type: ignore[return-value]


def general_questions(company: str | None) -> list[TeamPracticeQuestion]:
    """Asked in almost every interview; written here, not by the model."""
    name = (company or "").strip()
    return [
        TeamPracticeQuestion(
            key=INTRO_KEY,
            question="Tell me about yourself.",
            good_answer=[
                "About two minutes: your background, the experience most relevant to this "
                "role, and why you are applying now.",
                "One or two results that match this job's main requirements.",
            ],
            requirement=None,
        ),
        TeamPracticeQuestion(
            key=WHY_KEY,
            question=f"Why do you want to join {name}?" if name else "Why do you want this role?",
            good_answer=[
                "Something specific about the company: what it does, a recent result or "
                "news from your prep.",
                "How this role fits what you have done and what you want to do next.",
            ],
            requirement=None,
        ),
    ]


async def _criteria(session: AsyncSession, rubric_id: UUID) -> dict[str, Criterion]:
    rubric = await session.get(Rubric, rubric_id)
    if rubric is None:
        return {}
    criteria = [Criterion.model_validate(c) for c in rubric.criteria]
    return {c.key: c for c in criteria}


def _team_questions(
    practice_set: PracticeSet | None, criteria: dict[str, Criterion], company: str | None
) -> list[TeamPracticeQuestion]:
    if practice_set is None or practice_set.status != "ready":
        return []
    out = [
        TeamPracticeQuestion(
            key=q["key"],
            question=q["question"],
            good_answer=list(q.get("good_answer") or []),
            requirement=criteria[q["criterion_key"]].name
            if q["criterion_key"] in criteria
            else None,
        )
        for q in practice_set.questions
    ]
    return [*out, *general_questions(company)]


def shown_to_candidates(job: Job) -> bool:
    return job.prep_shown and SECTION not in (job.prep_hidden_sections or [])


async def team_view(session: AsyncSession, job: Job) -> TeamPractice:
    practice_set = await _set_for(session, job.rubric_id)
    criteria = await _criteria(session, job.rubric_id) if job.rubric_id else {}
    return TeamPractice(
        status=_status(practice_set),
        questions=_team_questions(practice_set, criteria, job.company),
        shown=shown_to_candidates(job),
        error_message=practice_set.error_message
        if practice_set is not None and practice_set.status == "failed"
        else None,
    )


async def retry(session: AsyncSession, job: Job) -> None:
    """Queue a failed set again (e.g. after a provider outage or an unanswered prompt)."""
    practice_set = await _set_for(session, job.rubric_id)
    if practice_set is None or practice_set.status != "failed":
        raise ValidationFailedError(
            "Only questions that failed to write can be retried", code="PRACTICE_NOT_FAILED"
        )
    practice_set.status = "queued"
    practice_set.error_code = practice_set.error_message = None
    practice_set.claimed_at = practice_set.started_at = practice_set.finished_at = None
    practice_set.duration_ms = None
    practice_set.queued_at = func.now()
    await session.commit()
    log.info("practice_retry", practice_set_id=str(practice_set.id), job_id=str(job.id))


async def candidate_view(session: AsyncSession, jc: JobCandidate, job: Job) -> PracticeView:
    if not shown_to_candidates(job):
        raise NotFoundError("The hiring team hasn't shared practice for this job")
    practice_set = await _set_for(session, job.rubric_id)
    criteria = await _criteria(session, job.rubric_id) if job.rubric_id else {}
    questions = _team_questions(practice_set, criteria, job.company)
    results: dict[str, CriterionEvaluation] = {}
    if jc.run_id is not None and jc.status == "scored":
        rows = (
            await session.execute(
                select(CriterionEvaluation).where(CriterionEvaluation.run_id == jc.run_id)
            )
        ).scalars()
        results = {r.criterion_key: r for r in rows}
    answers = {
        a.question_key: a
        for a in (
            await session.execute(
                select(PracticeAnswer).where(PracticeAnswer.job_candidate_id == jc.id)
            )
        ).scalars()
    }
    order = {key: n for n, key in enumerate(criteria)}

    def build(q: TeamPracticeQuestion) -> PracticeQuestion:
        result = results.get(q.key)
        if q.requirement is None:
            focus = "general"
        elif result is not None and result.outcome in _MET:
            focus = "show"
        else:
            focus = "prepare"
        answer = answers.get(q.key)
        return PracticeQuestion(
            **q.model_dump(),
            focus=focus,
            found=result.candidate_value
            if result is not None and result.evidence_strength in _EVIDENCED
            else None,
            practised=bool(answer and answer.practised),
            notes=answer.notes if answer else None,
        )

    built = [build(q) for q in questions]
    rank = {"prepare": 0, "show": 1, "general": 2}

    def sort_key(q: PracticeQuestion) -> tuple[int, int, int]:
        c = criteria.get(q.key)
        high = 0 if c is not None and c.importance == "high" else 1
        return (rank[q.focus], high, order.get(q.key, len(order)))

    built.sort(key=sort_key)
    return PracticeView(
        status=_status(practice_set),
        questions=built,
        practised=sum(q.practised for q in built),
        total=len(built),
    )


async def save(
    session: AsyncSession, jc: JobCandidate, job: Job, key: str, body: PracticeUpdate
) -> PracticeView:
    view = await candidate_view(session, jc, job)
    if key not in {q.key for q in view.questions}:
        raise NotFoundError("No such practice question")
    sent = body.model_fields_set
    values: dict[str, Any] = {}
    if "practised" in sent and body.practised is not None:
        values["practised"] = body.practised
    if "notes" in sent:
        notes = (body.notes or "").strip()
        values["notes"] = notes or None
        if notes and "practised" not in sent:
            values["practised"] = True  # writing an answer is practising it
    if values:
        await session.execute(
            insert(PracticeAnswer)
            .values(job_candidate_id=jc.id, question_key=key, **values)
            .on_conflict_do_update(
                constraint="uq_practice_answers_application_key",
                set_={**values, "updated_at": func.now()},
            )
        )
        await session.commit()
    return await candidate_view(session, jc, job)


async def practised_counts(session: AsyncSession, jc_ids: Sequence[UUID]) -> dict[UUID, int]:
    """Application -> questions ticked practised (only questions it can still see count
    the same; a stale key from an older set is rare and harmless for a count)."""
    if not jc_ids:
        return {}
    rows = await session.execute(
        select(PracticeAnswer.job_candidate_id, func.count())
        .where(PracticeAnswer.job_candidate_id.in_(list(jc_ids)), PracticeAnswer.practised)
        .group_by(PracticeAnswer.job_candidate_id)
    )
    return {jc_id: n for jc_id, n in rows.all()}


async def totals_for(session: AsyncSession, jc_ids: Sequence[UUID]) -> dict[UUID, int]:
    """Application -> questions its job offers (only jobs with a ready set), in one query."""
    if not jc_ids:
        return {}
    rows = await session.execute(
        select(JobCandidate.id, func.jsonb_array_length(PracticeSet.questions))
        .join(Job, Job.id == JobCandidate.job_id)
        .join(
            PracticeSet,
            (PracticeSet.rubric_id == Job.rubric_id)
            & (PracticeSet.prompt_version == practice_step.PROMPT_VERSION),
        )
        .where(JobCandidate.id.in_(list(jc_ids)), PracticeSet.status == "ready")
    )
    general = len(general_questions(None))
    return {jc_id: n + general for jc_id, n in rows.all()}
