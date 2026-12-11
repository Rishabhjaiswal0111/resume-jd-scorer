"""Resume fixes for one match (docs/adr/0019).

- Asked for: `request` queues one set per scoring run (the same run again changes
  nothing; a failed set is queued again). Nothing is counted against a plan.
- Written by the worker: `claim` then `generate` (one model call, no transaction held
  while it answers), like practice questions.
- Shown: `view` cuts it by plan. `resume_fixes` on: every fix. A student on their own plan
  without it: the first fix (key requirements first) and how many more there are. An
  institute's plan without it: not offered (FEATURE_NOT_IN_PLAN).

Debugging: each set keeps its status, timings, the model call (`llm_call_id`, purpose
`resume_fix`) and why it failed; logs `resume_fixes_*` carry the set id.
"""

import time
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.billing import controls
from app.billing import service as billing
from app.core.call_context import calls_for
from app.core.errors import AppError, FeatureNotInPlanError, LLMResponsePendingError, NotFoundError
from app.core.logging import get_logger
from app.core.timing import elapsed_ms
from app.db.models import (
    CriterionEvaluation,
    Document,
    Job,
    JobCandidate,
    ResumeFixSet,
    Rubric,
    ScoringRun,
    User,
)
from app.llm.client import LLMClient
from app.pipeline import resume_fixes as step
from app.pipeline.pii import redact
from app.schemas.fixes import ResumeFix, ResumeFixesView
from app.services.document_service import load_text
from app.storage.base import Storage

log = get_logger(__name__)

_FAILED = "We couldn't write fixes this time. Try again in a few minutes."
_PENDING = "Still being written. Check back in a few minutes."
SAMPLE = 1  # fixes shown without the feature


async def _access(session: AsyncSession, user: User) -> str:
    """'all', or 'sample' for a student on their own plan without the feature."""
    ents = billing.entitlements(await billing.subscription_for(session, user))
    if ents.has("resume_fixes"):
        return "all"
    if user.organization_id is None:
        return "sample"
    raise FeatureNotInPlanError(
        "Your institute's plan doesn't include resume fixes",
        details={"feature": "resume_fixes"},
    )


def _run_id(jc: JobCandidate) -> UUID:
    if jc.status != "scored" or jc.run_id is None:
        raise NotFoundError("Check your match first: fixes come from your result")
    return jc.run_id


async def _set(session: AsyncSession, run_id: UUID) -> ResumeFixSet | None:
    return (
        await session.execute(
            select(ResumeFixSet).where(
                ResumeFixSet.run_id == run_id, ResumeFixSet.prompt_version == step.PROMPT_VERSION
            )
        )
    ).scalar_one_or_none()


async def view(session: AsyncSession, user: User, jc: JobCandidate, job: Job) -> ResumeFixesView:
    access = await _access(session, user)
    await session.commit()  # subscription_for may have applied a due change
    run_id = _run_id(jc)
    fix_set = await _set(session, run_id)
    if fix_set is None:
        return ResumeFixesView(status="none", fixes=[])
    if fix_set.status != "ready":
        message = None
        if fix_set.status == "failed":
            message = _PENDING if fix_set.error_code == "LLM_RESPONSE_PENDING" else _FAILED
        return ResumeFixesView(status=fix_set.status, fixes=[], message=message)
    fixes = await _shown(session, run_id, fix_set)
    if access == "sample":
        return ResumeFixesView(
            status="ready", fixes=fixes[:SAMPLE], locked=max(0, len(fixes) - SAMPLE)
        )
    return ResumeFixesView(status="ready", fixes=fixes)


async def _shown(session: AsyncSession, run_id: UUID, fix_set: ResumeFixSet) -> list[ResumeFix]:
    """The stored fixes with each requirement's name and outcome, in the stored order."""
    run = await session.get(ScoringRun, run_id)
    rubric = await session.get(Rubric, run.rubric_id) if run and run.rubric_id else None
    criteria = rubric.criteria if rubric else []
    names = {str(c.get("key")): str(c.get("name") or "") for c in criteria}
    outcomes = {
        r.criterion_key: step.GAP_OUTCOMES.get(r.outcome, "unclear")
        for r in (
            await session.execute(
                select(CriterionEvaluation).where(CriterionEvaluation.run_id == run_id)
            )
        ).scalars()
    }
    return [
        ResumeFix(
            key=f["key"],
            requirement=names.get(f["key"]) or f["key"],
            outcome=outcomes.get(f["key"], "unclear"),
            suggestion=f["suggestion"],
            place=f.get("place", ""),
            only_if=f.get("only_if", ""),
        )
        for f in fix_set.fixes
    ]


async def request(session: AsyncSession, user: User, jc: JobCandidate, job: Job) -> ResumeFixesView:
    """Write fixes for this match (once per scoring run; a failed set is tried again)."""
    await _access(session, user)
    await controls.require_off(session, "pause_scoring")
    run_id = _run_id(jc)
    existing = await _set(session, run_id)
    if existing is None:
        await session.execute(
            insert(ResumeFixSet)
            .values(
                run_id=run_id,
                user_id=user.id,
                job_candidate_id=jc.id,
                prompt_version=step.PROMPT_VERSION,
                status="queued",
                fixes=[],
            )
            .on_conflict_do_nothing(constraint="uq_resume_fix_sets_run_prompt")
        )
        log.info("resume_fixes_queued", run_id=str(run_id), job_candidate_id=str(jc.id))
    elif existing.status == "failed":
        existing.status, existing.error_code, existing.error_message = "queued", None, None
        existing.claimed_at, existing.queued_at = None, func.now()
        log.info("resume_fixes_requeued", resume_fix_set_id=str(existing.id))
    await session.commit()
    return await view(session, user, jc, job)


# ---------------------------------------------------------------------- the worker


async def claim(session: AsyncSession, stale_before: Any) -> UUID | None:
    pick = (
        select(ResumeFixSet.id)
        .where(
            (ResumeFixSet.status == "queued")
            | ((ResumeFixSet.status == "generating") & (ResumeFixSet.claimed_at < stale_before))
        )
        .order_by(ResumeFixSet.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    set_id = (
        await session.execute(
            update(ResumeFixSet)
            .where(ResumeFixSet.id == pick)
            .values(status="generating", claimed_at=func.now(), started_at=func.now())
            .returning(ResumeFixSet.id)
        )
    ).scalar_one_or_none()
    await session.commit()
    return set_id


async def generate(
    sessionmaker: async_sessionmaker[AsyncSession],
    storage: Storage,
    client: LLMClient,
    set_id: UUID,
    model: str,
) -> None:
    started = time.perf_counter()
    async with sessionmaker() as session:
        found = (
            await session.execute(
                select(ResumeFixSet, ScoringRun, Rubric)
                .join(ScoringRun, ScoringRun.id == ResumeFixSet.run_id)
                .join(Rubric, Rubric.id == ScoringRun.rubric_id)
                .where(ResumeFixSet.id == set_id)
            )
        ).one_or_none()
        if found is None:
            await session.commit()
            return
        fix_set, run, rubric = found
        results = {
            r.criterion_key: r
            for r in (
                await session.execute(
                    select(CriterionEvaluation).where(CriterionEvaluation.run_id == run.id)
                )
            ).scalars()
        }
        resume = await session.get(Document, run.resume_document_id)
        job_id = (
            await session.execute(
                select(JobCandidate.job_id).where(JobCandidate.id == fix_set.job_candidate_id)
            )
        ).scalar_one_or_none()
        user_id, run_id = fix_set.user_id, run.id
        await session.commit()  # no transaction held while the model answers
    items = step.gaps(rubric.criteria or [], results)
    values: dict[str, Any]
    try:
        if not items:  # nothing missing: nothing to write, no call
            values = {"status": "ready", "fixes": [], "dropped": 0, "model": None}
        else:
            if resume is None:
                raise AppError("The resume is gone", code="RESUME_MISSING")
            text = redact(await load_text(storage, resume)).text
            with calls_for(
                "resume_fix",
                user_id=user_id,
                job_id=job_id,
                origin="worker",
                extra={"resume_fix_set_id": set_id},
            ):
                out = await step.write_fixes(
                    client,
                    title=rubric.title,
                    items=items,
                    resume_text=text,
                    run_id=run_id,
                    model=model,
                )
            values = {
                "status": "ready",
                "fixes": out.fixes,
                "dropped": out.dropped,
                "llm_call_id": out.call_ids[-1],
                "model": model,
            }
        values.update(error_code=None, error_message=None)
    except AppError as error:
        message = _PENDING if isinstance(error, LLMResponsePendingError) else error.message
        values = {"status": "failed", "error_code": error.code, "error_message": message[:2000]}
    except Exception as error:  # a bug: fail it, or it is re-claimed forever
        log.exception("resume_fixes_crashed", resume_fix_set_id=str(set_id))
        values = {
            "status": "failed",
            "error_code": "INTERNAL_ERROR",
            "error_message": f"Internal error ({type(error).__name__})",
        }
    duration = elapsed_ms(started)
    async with sessionmaker() as session:
        await session.execute(
            update(ResumeFixSet)
            .where(ResumeFixSet.id == set_id)
            .values(**values, finished_at=func.now(), duration_ms=duration, claimed_at=None)
        )
        await session.commit()
    log.info(
        "resume_fixes_done",
        resume_fix_set_id=str(set_id),
        status=values["status"],
        fixes=len(values.get("fixes", [])),
        asked=len(items),
        duration_ms=duration,
    )
