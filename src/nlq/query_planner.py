"""Structured analytical query plans and session conversation context."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class QueryPlan:
    """Validated intermediate representation between NL parser and executor."""

    raw_question: str
    status: str = "ok"  # ok | ambiguous | missing_data | unsupported | empty | blocked
    intent: str = "dynamic_query"
    special_handler: str | None = None
    # e.g. None | "why_night_loses" | "what_if_store_cost" | "experiment"
    #      | "forecast" | "data_quality" | "night_day_cohorts" | "repeat_overview"
    #      | "first_vs_last_4w" | "overall_profitability" | "novelties"

    metrics: list[str] = field(default_factory=list)
    dimensions: list[str] = field(default_factory=list)

    # Structured filters
    cities: list[str] | None = None
    stores: list[str] | None = None
    day_part: str | None = None  # "Night" | "Day" | None
    time_scope: str | None = None  # "since_launch" | "pre_launch" | "all_time" | None
    months: list[int] | None = None
    weeks: list[int] | None = None
    weekday_type: str | None = None  # "Weekday" | "Weekend" | None
    promo_codes: list[str] | None = None
    experiment_group: str | None = None  # "free_delivery" | "control" | None
    explicit_date_range: tuple[Any, Any] | None = None
    invalid_date_error: str | None = None
    hours: list[int] | None = None

    # Ordering / ranking
    sort_by: str | None = None
    sort_dir: str = "desc"  # "desc" | "asc"
    limit: int | None = None
    is_comparison: bool = False
    is_ranking: bool = False
    is_pct_share: bool = False

    # What-if scenario parameters (e.g., store cost -30%, delivery/rider cost +10%)
    store_cost_reduction_pct: float | None = None
    rider_cost_change_pct: float | None = None

    # Override tracking (vs global sidebar filters)
    override_sidebar_cities: bool = False
    override_sidebar_dates: bool = False
    override_reason: str = ""

    # Context / clarification metadata
    follow_up_used: bool = False
    clarification_question: str | None = None
    error_detail: str | None = None
    suggested_questions: list[str] = field(default_factory=list)


@dataclass
class ConversationContext:
    """Lightweight session state enabling natural follow-up questions."""

    last_question: str | None = None
    last_metrics: list[str] = field(default_factory=list)
    last_dimensions: list[str] = field(default_factory=list)
    last_cities: list[str] | None = None
    last_stores: list[str] | None = None
    last_day_part: str | None = None
    last_time_scope: str | None = None
    last_top_entity: str | None = None  # e.g., "Bengaluru" or "SBEN00"
    last_top_entity_dim: str | None = None  # e.g., "city" or "store"
    last_special_handler: str | None = None
    last_sql: str | None = None
    last_methodology: str | None = None
    last_applied_filters: str | None = None
    last_row_count: int = 0
    last_headline: str | None = None

    def to_summary(self) -> str:
        parts = []
        if self.last_top_entity:
            parts.append(f"focus={self.last_top_entity}")
        if self.last_cities:
            parts.append(f"cities={','.join(self.last_cities)}")
        if self.last_day_part:
            parts.append(f"window={self.last_day_part}")
        if self.last_metrics:
            parts.append(f"metrics={','.join(self.last_metrics)}")
        return " | ".join(parts) if parts else "No prior context"
