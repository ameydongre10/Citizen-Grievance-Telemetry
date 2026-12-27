"""Single source of truth for all domain numbers, thresholds, and weights."""

from dataclasses import dataclass

from app.domain.enums import Category, Urgency


@dataclass(frozen=True)
class DomainRulesConfig:
    """All tunable business-logic numbers for SLA, urgency, clustering, impact, and ward score."""

    # Display timezone (timestamps stored in UTC)
    display_timezone: str = "Asia/Kolkata"

    # Configurable SLA hours per category
    sla_hours_by_category: tuple[tuple[Category, int], ...] = (
        (Category.GARBAGE, 12),
        (Category.WATER_SEWAGE, 24),
        (Category.POTHOLE, 72),
        (Category.STREETLIGHT, 48),
        (Category.OTHER, 72),
    )

    # SLA percentage thresholds
    sla_amber_threshold_pct: float = 75.0
    sla_red_threshold_pct: float = 100.0

    # Urgency ordering and base rules
    urgency_order: tuple[Urgency, ...] = (
        Urgency.LOW,
        Urgency.MEDIUM,
        Urgency.HIGH,
        Urgency.CRITICAL,
    )
    poi_proximity_radius_m: float = 200.0
    poi_urgency_boost: int = 1
    hazard_urgency_boost: int = 1
    hazard_keywords: tuple[str, ...] = (
        "open manhole",
        "live wire",
        "sewage overflow",
    )

    # Clustering and GPS thresholds
    cluster_radius_m: float = 150.0
    max_auto_merge_gps_accuracy_m: float = 100.0
    advisory_lock_namespace: int = 1001

    # Impact and hotspot thresholds
    impact_log_multiplier: float = 20.0
    impact_max_score: int = 100
    hotspot_min_distinct_citizens: int = 5

    # Ward score (rolling 30 days)
    ward_score_window_days: int = 30
    ward_score_min_items: int = 5
    ward_weight_speed: float = 0.30
    ward_weight_sla_compliance: float = 0.35
    ward_weight_verification_pass_rate: float = 0.35
    ward_speed_horizon_multiplier: float = 2.0
    ward_fake_closure_penalty_per_item: float = 5.0
    ward_fake_closure_penalty_cap: float = 30.0
    ward_score_min: float = 0.0
    ward_score_max: float = 100.0

    # Phase 3: Pilot city bounds (Kanpur metro bounding box), media, AI, auth, escalation
    city_lat_min: float = 26.20
    city_lat_max: float = 26.70
    city_lon_min: float = 80.05
    city_lon_max: float = 80.60
    max_photo_bytes: int = 8 * 1024 * 1024
    max_complaint_text_chars: int = 4000
    ai_min_confidence: float = 0.60
    ai_timeout_ms: int = 8000
    verification_auto_close_hours: int = 72
    verification_rejects_required_without_photo: int = 2
    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 5
    rate_limit_window_seconds: int = 60
    rate_limit_ip_max: int = 30
    rate_limit_phone_max: int = 5
    default_page_size: int = 20
    max_page_size: int = 100

    # Phase 6: Government bridge & retry backoff
    bridge_max_attempts: int = 3
    bridge_retry_backoff_seconds: tuple[int, ...] = (30, 120, 300)
    playwright_timeout_ms: int = 10000

    def sla_hours_for(self, category: Category) -> int:
        """Return configured SLA hours for the given category."""
        mapping = dict(self.sla_hours_by_category)
        if category not in mapping:
            raise ValueError(f"Unsupported category: {category}")
        return mapping[category]


DEFAULT_RULES_CONFIG = DomainRulesConfig()
