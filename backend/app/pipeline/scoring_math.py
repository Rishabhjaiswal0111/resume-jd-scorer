"""Deterministic score computation (PLAN.md §7, docs/scoring-spec.md).

PURE: no I/O, no DB, no clock, no randomness. Same inputs => same output, forever.
All arithmetic is Decimal. Any behaviour change here MUST bump ENGINE_VERSION.

Engine 1.1.0 (changes from 1.0.0):
- `verify_in_screening` criteria the resume is silent on become "Unknown": excluded from
  the score (their bucket weight is re-split over the rest) and listed as screening items.
- Criteria sharing a `group` lose at most the single biggest loss in that group, so one
  missing theme (e.g. e-commerce payments) is not counted several times.
- A failed `knockout` criterion caps the score at 49 and sets the verdict "Not eligible".
- The flat -30 hard-fail penalty is off by default (still available via config).
- Every result carries a verdict tier.

Engine 1.2.0: the final score is a whole number (half up). Every intermediate value in
the breakdown stays exact.

Engine 1.3.0 (negative-case review, 2026-11-19):
- "No evidence, no credit" covers every positive operator: a preferred / nice-to-have the
  resume doesn't show (or contradicts) is a Fail even if the model said Pass, as must-haves
  already were. A silent may_avoid passes, as must_avoid already did.
- A knock-out only counts on must_have / must_avoid: failing a nice-to-have marked
  knock-out (a rubric slip) no longer caps the score or sets "Not eligible".
- Duplicate criterion keys are rejected instead of silently double-counted.
- A knock-out must-have the resume is silent on is Unknown (a screening question, out of
  the score) instead of a Fail that capped the score at 49 / "Not eligible". Only a resume
  that shows the candidate fails it (contradicted / falls short) makes them ineligible.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from app.schemas.evaluation import CoreLevel, CriterionResult, Outcome, RoleOverlapLevel
from app.schemas.rubric import KNOCKOUT_OPERATORS, OPERATORS, Criterion, Operator

ENGINE_VERSION = "1.3.0"

FinalOutcome = Literal["Full Pass", "Partial Pass", "Fail", "Unknown"]
Verdict = Literal["Strong fit", "Possible fit", "Weak fit", "Not eligible"]

BUCKET_WEIGHTS: Mapping[str, Decimal] = {
    "must_have": Decimal(45),
    "preferred": Decimal(20),
    "nice_to_have": Decimal(5),
    "must_avoid": Decimal(10),
    "may_avoid": Decimal(0),
    "role_overlap": Decimal(10),
    "core_requirement": Decimal(10),
}
IMPORTANCE_FACTORS: Mapping[str, Decimal] = {"high": Decimal(2), "normal": Decimal(1)}

OUTCOME_PCT: Mapping[str, Decimal] = {
    "Full Pass": Decimal(100),
    "Partial Pass": Decimal(50),
    "Fail": Decimal(0),
    "Unknown": Decimal(0),  # weight is 0 too: excluded from the score
}
ROLE_OVERLAP_PCT: Mapping[RoleOverlapLevel, Decimal] = {
    "Strong": Decimal(100),
    "Moderate": Decimal(50),
    "Weak": Decimal(25),
    "None": Decimal(0),
}
CORE_PCT: Mapping[CoreLevel, Decimal] = {
    "Clear": Decimal(100),
    "Partial": Decimal(50),
    "Weak": Decimal(25),
    "None": Decimal(0),
}
ROLE_OVERLAP_CAP: Mapping[RoleOverlapLevel, Decimal] = {
    "None": Decimal(49),
    "Weak": Decimal(59),
    "Moderate": Decimal(79),
}
CORE_CAP: Mapping[CoreLevel, Decimal] = {
    "None": Decimal(49),
    "Weak": Decimal(59),
    "Partial": Decimal(79),
}
KNOCKOUT_CAP = Decimal(49)
HARD_FAIL_PENALTY = Decimal(30)
VERDICT_STRONG = Decimal(75)
VERDICT_POSSIBLE = Decimal(50)
NO_EVIDENCE = ("not_evidenced", "contradicted")
POSITIVE_OPERATORS = frozenset({"must_have", "preferred", "nice_to_have"})
AVOID_OPERATORS = frozenset({"must_avoid", "may_avoid"})

_CENT = Decimal("0.01")
_WHOLE = Decimal(1)
_HUNDRED = Decimal(100)


def _r2(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ScoringConfig:
    hard_fail_penalty: bool = False


@dataclass(frozen=True)
class ScoredCriterion:
    key: str
    operator: Operator
    importance: str
    llm_outcome: Outcome
    outcome: FinalOutcome
    evidence_strength: str
    forced: str | None  # "fail_no_evidence" | "pass_absent" | "unknown_screen" | None
    weight: Decimal
    earned: Decimal
    knockout: bool = False
    group: str = ""

    @property
    def was_forced_fail(self) -> bool:
        return self.forced == "fail_no_evidence"


@dataclass(frozen=True)
class ScoreResult:
    score: Decimal
    criteria: list[ScoredCriterion]
    verdict: Verdict = "Weak fit"
    screening: list[str] = field(default_factory=list)  # criterion keys to ask about
    breakdown: dict[str, Any] = field(default_factory=dict)
    engine_version: str = ENGINE_VERSION


def split_bucket_weight(bucket_weight: Decimal, importances: Sequence[str]) -> list[Decimal]:
    """Split a bucket's weight across its criteria by importance (high=2, normal=1).

    Each share is rounded to 2 dp; the rounding drift goes to the first high-importance
    item (or the first item if none is high), so shares always sum to the bucket weight.
    """
    if not importances:
        return []
    factors = [IMPORTANCE_FACTORS[i] for i in importances]
    total = sum(factors, Decimal(0))
    shares = [_r2(bucket_weight * f / total) for f in factors]
    drift = bucket_weight - sum(shares, Decimal(0))
    if drift:
        target = next((i for i, imp in enumerate(importances) if imp == "high"), 0)
        shares[target] += drift
    return shares


def _final_outcome(
    criterion: Criterion, result: CriterionResult
) -> tuple[FinalOutcome, str | None]:
    silent = result.evidence_strength == "not_evidenced"
    # A silent knock-out must-have is a question, not a verdict: "Not eligible" needs the
    # resume to show the candidate fails it (contradicted, or evidence that falls short).
    silent_knockout = criterion.knockout and criterion.operator == "must_have"
    if silent and (criterion.verify_in_screening or silent_knockout):
        return "Unknown", "unknown_screen"
    if criterion.operator in POSITIVE_OPERATORS and result.evidence_strength in NO_EVIDENCE:
        return "Fail", ("fail_no_evidence" if result.outcome != "Fail" else None)
    if criterion.operator in AVOID_OPERATORS and result.evidence_strength in NO_EVIDENCE:
        return "Full Pass", ("pass_absent" if result.outcome != "Full Pass" else None)
    return result.outcome, None


def verdict_for(score: Decimal, knockout_failed: bool = False) -> Verdict:
    if knockout_failed:
        return "Not eligible"
    if score >= VERDICT_STRONG:
        return "Strong fit"
    if score >= VERDICT_POSSIBLE:
        return "Possible fit"
    return "Weak fit"


def compute_score(
    criteria: Sequence[Criterion],
    results: Mapping[str, CriterionResult],
    role_overlap: RoleOverlapLevel,
    core_requirement: CoreLevel,
    config: ScoringConfig | None = None,
) -> ScoreResult:
    """Turn graded criteria into a 0-100 score with a full, JSON-ready breakdown.

    `results` must contain every criterion key (the evaluate step guarantees this).
    """
    config = config or ScoringConfig()
    keys = [c.key for c in criteria]
    if duplicates := sorted({k for k in keys if keys.count(k) > 1}):
        raise ValueError(f"duplicate criterion keys: {duplicates}")
    missing = [c.key for c in criteria if c.key not in results]
    if missing:
        raise ValueError(f"missing results for criteria: {missing}")

    outcomes = {c.key: _final_outcome(c, results[c.key]) for c in criteria}

    # 1-3. weights (Unknown criteria get none), percentages, earned
    scored: list[ScoredCriterion] = []
    buckets: list[dict[str, Any]] = []
    forfeited = Decimal(0)
    for operator in OPERATORS:
        bucket_weight = BUCKET_WEIGHTS[operator]
        in_bucket = [c for c in criteria if c.operator == operator]
        scorable = [c for c in in_bucket if outcomes[c.key][0] != "Unknown"]
        weights = dict(
            zip(
                [c.key for c in scorable],
                split_bucket_weight(bucket_weight, [c.importance for c in scorable]),
                strict=True,
            )
        )
        bucket_earned = Decimal(0)
        for criterion in in_bucket:
            outcome, forced = outcomes[criterion.key]
            weight = weights.get(criterion.key, Decimal(0))
            earned = weight * OUTCOME_PCT[outcome] / _HUNDRED
            bucket_earned += earned
            scored.append(
                ScoredCriterion(
                    key=criterion.key,
                    operator=criterion.operator,
                    importance=criterion.importance,
                    llm_outcome=results[criterion.key].outcome,
                    outcome=outcome,
                    evidence_strength=results[criterion.key].evidence_strength,
                    forced=forced,
                    weight=weight,
                    earned=earned,
                    knockout=criterion.knockout,
                    group=criterion.group,
                )
            )
        if not scorable:
            forfeited += bucket_weight
        buckets.append(
            {
                "bucket": operator,
                "weight": bucket_weight,
                "items": len(scorable),
                "unknown": len(in_bucket) - len(scorable),
                "forfeited": not scorable,
                "earned": bucket_earned,
            }
        )

    # Group relief: within a group only the single biggest loss counts.
    group_adjustments: list[dict[str, Any]] = []
    group_names = sorted({s.group for s in scored if s.group and s.weight > 0})
    for name in group_names:
        members = [s for s in scored if s.group == name and s.weight > 0]
        losses = [s.weight - s.earned for s in members]
        relief = sum(losses, Decimal(0)) - max(losses)
        if len(members) > 1 and relief > 0:
            group_adjustments.append(
                {"group": name, "criteria": [s.key for s in members], "relief": relief}
            )
    group_relief = sum((g["relief"] for g in group_adjustments), Decimal(0))

    role_weight = BUCKET_WEIGHTS["role_overlap"]
    core_weight = BUCKET_WEIGHTS["core_requirement"]
    role_earned = role_weight * ROLE_OVERLAP_PCT[role_overlap] / _HUNDRED
    core_earned = core_weight * CORE_PCT[core_requirement] / _HUNDRED
    role_cap = ROLE_OVERLAP_CAP.get(role_overlap)
    core_cap = CORE_CAP.get(core_requirement)
    holistic = [
        {
            "key": "role_overlap",
            "level": role_overlap,
            "weight": role_weight,
            "pct": ROLE_OVERLAP_PCT[role_overlap],
            "earned": role_earned,
            "cap": role_cap,
        },
        {
            "key": "core_requirement",
            "level": core_requirement,
            "weight": core_weight,
            "pct": CORE_PCT[core_requirement],
            "earned": core_earned,
            "cap": core_cap,
        },
    ]

    # 4. forfeit empty buckets and rescale
    criteria_earned = sum((s.earned for s in scored), Decimal(0))
    earned_total = criteria_earned + group_relief + role_earned + core_earned
    denominator = _HUNDRED - forfeited
    raw_score = earned_total / denominator * _HUNDRED

    # 5. caps (lowest wins), including failed knock-outs
    knockouts_failed = [
        s.key
        for s in scored
        if s.knockout and s.operator in KNOCKOUT_OPERATORS and s.outcome == "Fail"
    ]
    caps: list[dict[str, Any]] = []
    if role_cap is not None:
        caps.append({"source": "role_overlap", "level": role_overlap, "cap": role_cap})
    if core_cap is not None:
        caps.append({"source": "core_requirement", "level": core_requirement, "cap": core_cap})
    for key in knockouts_failed:
        caps.append({"source": f"knockout:{key}", "level": "Fail", "cap": KNOCKOUT_CAP})
    effective_cap = min((c["cap"] for c in caps), default=None)
    after_caps = raw_score if effective_cap is None else min(raw_score, effective_cap)

    # 6. optional hard-fail penalty (off by default since 1.1.0)
    hard_fails = [
        s.key
        for s in scored
        if s.operator == "must_have" and s.importance == "high" and s.outcome == "Fail"
    ]
    penalty_applied = config.hard_fail_penalty and bool(hard_fails)
    after_penalty = after_caps - (HARD_FAIL_PENALTY if penalty_applied else Decimal(0))

    # 7. clamp + round to a whole number, then verdict
    final = max(Decimal(0), min(_HUNDRED, after_penalty)).quantize(_WHOLE, rounding=ROUND_HALF_UP)
    verdict = verdict_for(final, bool(knockouts_failed))
    screening = [s.key for s in scored if s.outcome == "Unknown"]

    breakdown: dict[str, Any] = {
        "engine_version": ENGINE_VERSION,
        "config": {
            "bucket_weights": dict(BUCKET_WEIGHTS),
            "importance_factors": dict(IMPORTANCE_FACTORS),
            "hard_fail_penalty": {"enabled": config.hard_fail_penalty, "points": HARD_FAIL_PENALTY},
        },
        "buckets": buckets,
        "criteria": [
            {
                "key": s.key,
                "operator": s.operator,
                "importance": s.importance,
                "evidence_strength": s.evidence_strength,
                "llm_outcome": s.llm_outcome,
                "outcome": s.outcome,
                "forced": s.forced,
                "knockout": s.knockout,
                "group": s.group,
                "weight": s.weight,
                "pct": OUTCOME_PCT[s.outcome],
                "earned": s.earned,
            }
            for s in scored
        ],
        "group_adjustments": group_adjustments,
        "holistic": holistic,
        "criteria_earned": criteria_earned,
        "group_relief": group_relief,
        "earned_total": earned_total,
        "forfeited_weight": forfeited,
        "denominator": denominator,
        "raw_score": raw_score,
        "caps": {
            "triggered": caps,
            "effective_cap": effective_cap,
            "binding": effective_cap is not None and raw_score > effective_cap,
        },
        "score_after_caps": after_caps,
        "penalty": {
            "applied": penalty_applied,
            "points": HARD_FAIL_PENALTY if penalty_applied else Decimal(0),
            "triggered_by": hard_fails,
        },
        "score_after_penalty": after_penalty,
        "final_score": final,
        "knockouts_failed": knockouts_failed,
        "screening": screening,
        "verdict": verdict,
    }
    return ScoreResult(
        score=final,
        criteria=scored,
        verdict=verdict,
        screening=screening,
        breakdown=to_jsonable(breakdown),
    )


def to_jsonable(value: Any) -> Any:
    """Decimals -> strings (exact), recursively. Keeps breakdown JSONB-safe and lossless."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value == value.to_integral() else str(value)
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [to_jsonable(v) for v in value]
    return value
