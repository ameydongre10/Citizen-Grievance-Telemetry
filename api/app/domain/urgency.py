"""Pure urgency computation service."""

from app.domain.config import DEFAULT_RULES_CONFIG, DomainRulesConfig
from app.domain.enums import Category, Urgency


def base_urgency_for_category(category: Category) -> Urgency:
    """Return base urgency level from category (SPEC.md)."""
    if category == Category.WATER_SEWAGE:
        return Urgency.HIGH
    if category == Category.POTHOLE:
        return Urgency.MEDIUM
    return Urgency.LOW


def detect_hazard(text: str, config: DomainRulesConfig = DEFAULT_RULES_CONFIG) -> bool:
    """Detect hazard keywords in complaint text."""
    lowered = text.lower()
    return any(keyword in lowered for keyword in config.hazard_keywords)


def compute_urgency(
    *,
    category: Category,
    near_hospital_or_school: bool = False,
    has_hazard: bool = False,
    ai_suggested_urgency: Urgency | None = None,
    config: DomainRulesConfig = DEFAULT_RULES_CONFIG,
) -> Urgency:
    """Compute final urgency level capped at Critical.

    AI may raise urgency above the rule-computed level, never lower it.
    """
    order = config.urgency_order
    idx = order.index(base_urgency_for_category(category))

    if near_hospital_or_school:
        idx += config.poi_urgency_boost
    if has_hazard:
        idx += config.hazard_urgency_boost

    idx = min(idx, len(order) - 1)
    rule_urgency = order[idx]

    if ai_suggested_urgency is not None:
        ai_idx = order.index(ai_suggested_urgency)
        if ai_idx > idx:
            return order[ai_idx]

    return rule_urgency
