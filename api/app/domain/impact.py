"""Pure impact score and hotspot computation."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig


@dataclass(frozen=True)
class ImpactSummary:
    """Calculated impact metrics for an incident."""

    distinct_citizens: int
    score: int
    is_hotspot: bool


def compute_impact(
    citizen_ids: Iterable[UUID | str],
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> ImpactSummary:
    """Compute Impact = min(100, round(20 * log2(n + 1))) from distinct citizens."""
    distinct_count = len(set(citizen_ids))
    raw_score = config.impact_log_multiplier * math.log2(distinct_count + 1)
    score = min(config.impact_max_score, round(raw_score))
    is_hotspot = distinct_count >= config.hotspot_min_distinct_citizens
    return ImpactSummary(
        distinct_citizens=distinct_count,
        score=score,
        is_hotspot=is_hotspot,
    )
