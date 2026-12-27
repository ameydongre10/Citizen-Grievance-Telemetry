"""Pure ward score calculation service (last 30 days)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import WorkflowStatus
from app.domain.sla import default_utc_clock, ensure_utc, evaluate_sla

RESOLVED_STATUSES = frozenset(
    {
        WorkflowStatus.RESOLVED_PENDING_VERIFICATION,
        WorkflowStatus.VERIFIED_CLOSED,
        WorkflowStatus.UNVERIFIED_CLOSED,
    }
)


@dataclass(frozen=True)
class WardIncidentRecord:
    """Minimal incident snapshot needed for ward score aggregation."""

    created_at: datetime
    sla_hours: int | float
    status: WorkflowStatus
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    reopened_count: int = 0
    fake_closure_count: int = 0


@dataclass(frozen=True)
class WardScoreResult:
    """Computed ward score and factor breakdown."""

    total_items: int
    score: float | None
    display_label: str
    speed_score: float | None
    sla_compliance_score: float | None
    verification_pass_rate_score: float | None
    fake_closures: int
    penalty_points: float
    missing_factors: tuple[str, ...]


def compute_ward_score(
    incidents: Sequence[WardIncidentRecord],
    *,
    clock: Callable[[], datetime] = default_utc_clock,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> WardScoreResult:
    """Compute the 30-day rolling ward score per SPEC.md.

    - Filters incidents to the rolling window [now - 30d, now].
    - Fewer than 5 items -> score is None, display_label is "Not enough data".
    - Missing factors (denominator == 0) are NEVER treated as 0 or 100.
    """
    now_utc = ensure_utc(clock())
    window_start = now_utc - timedelta(days=config.ward_score_window_days)

    window_items = [
        item
        for item in incidents
        if window_start <= ensure_utc(item.created_at) <= now_utc
    ]
    total_items = len(window_items)

    speed_values: list[float] = []
    resolved_count = 0
    resolved_within_sla_count = 0
    open_breached_count = 0
    verified_count = 0
    reopened_count = 0
    fake_closures = 0

    for item in window_items:
        sla_eval = evaluate_sla(
            created_at=item.created_at,
            sla_hours=item.sla_hours,
            status=item.status,
            resolved_at=item.resolved_at,
            closed_at=item.closed_at,
            clock=lambda n=now_utc: n,
            config=config,
        )

        if item.status in RESOLVED_STATUSES and item.resolved_at is not None:
            resolved_count += 1
            elapsed_hours = sla_eval.elapsed_seconds / 3600.0
            horizon_hours = config.ward_speed_horizon_multiplier * float(item.sla_hours)
            item_speed = max(0.0, 1.0 - (elapsed_hours / horizon_hours)) * 100.0
            speed_values.append(item_speed)

            if sla_eval.percent < config.sla_red_threshold_pct:
                resolved_within_sla_count += 1
        elif item.status in {
            WorkflowStatus.SUBMITTED,
            WorkflowStatus.ASSIGNED,
            WorkflowStatus.REOPENED,
        }:
            if sla_eval.percent >= config.sla_red_threshold_pct:
                open_breached_count += 1

        if item.status == WorkflowStatus.VERIFIED_CLOSED:
            verified_count += 1

        reopened_count += max(0, item.reopened_count)
        fake_closures += max(0, item.fake_closure_count)

    speed_score: float | None = (
        sum(speed_values) / len(speed_values) if speed_values else None
    )

    compliance_denom = resolved_count + open_breached_count
    sla_compliance_score: float | None = (
        (resolved_within_sla_count / compliance_denom) * 100.0
        if compliance_denom > 0
        else None
    )

    pass_denom = verified_count + reopened_count
    verification_pass_rate_score: float | None = (
        (verified_count / pass_denom) * 100.0 if pass_denom > 0 else None
    )

    missing_factors: list[str] = []
    if speed_score is None:
        missing_factors.append("speed")
    if sla_compliance_score is None:
        missing_factors.append("sla_compliance")
    if verification_pass_rate_score is None:
        missing_factors.append("verification_pass_rate")

    penalty_points = min(
        config.ward_fake_closure_penalty_cap,
        config.ward_fake_closure_penalty_per_item * fake_closures,
    )

    if total_items < config.ward_score_min_items or missing_factors:
        return WardScoreResult(
            total_items=total_items,
            score=None,
            display_label="Not enough data",
            speed_score=speed_score,
            sla_compliance_score=sla_compliance_score,
            verification_pass_rate_score=verification_pass_rate_score,
            fake_closures=fake_closures,
            penalty_points=penalty_points,
            missing_factors=tuple(missing_factors),
        )

    raw_score = (
        config.ward_weight_speed * speed_score
        + config.ward_weight_sla_compliance * sla_compliance_score
        + config.ward_weight_verification_pass_rate * verification_pass_rate_score
        - penalty_points
    )
    clamped = max(config.ward_score_min, min(config.ward_score_max, raw_score))

    return WardScoreResult(
        total_items=total_items,
        score=round(clamped, 2),
        display_label=f"{round(clamped, 2)}",
        speed_score=round(speed_score, 2),
        sla_compliance_score=round(sla_compliance_score, 2),
        verification_pass_rate_score=round(verification_pass_rate_score, 2),
        fake_closures=fake_closures,
        penalty_points=penalty_points,
        missing_factors=(),
    )
