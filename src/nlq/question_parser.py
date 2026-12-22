"""Semantic natural-language parser turning open-ended questions into QueryPlans."""
from __future__ import annotations

import datetime as dt
import difflib
import re
from typing import Any

from src.nlq.metric_catalog import (
    CANONICAL_CITIES,
    CITY_SYNONYMS,
    METRIC_CATALOG,
    MISSING_DATA_CONCEPTS,
    MONTH_MAP,
)
from src.nlq.query_planner import ConversationContext, QueryPlan

# Detect destructive/raw SQL injection attempts
SQL_INJECTION_RE = re.compile(
    r"(;\s*(drop|delete|insert|update|alter|truncate|create|grant|revoke)\b)"
    r"|(\b(drop\s+table|delete\s+from|truncate\s+table|insert\s+into|update\s+\w+\s+set|alter\s+table)\b)"
    r"|(--\s*$|/\*.*?\*/)",
    re.IGNORECASE,
)

# Detect explicit valid/invalid ISO dates (YYYY-MM-DD)
ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
STORE_ID_RE = re.compile(r"\b(S(?:BEN|MUM|GUR|HYD)\d{2})\b", re.IGNORECASE)
TOP_N_RE = re.compile(r"\b(top|bottom|first|last|best|worst)\s+(\d{1,2})\b", re.IGNORECASE)
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def _extract_cities(text: str) -> list[str]:
    """Extract canonical cities including common aliases & minor typos."""
    found: list[str] = []
    lower = text.lower()
    tokens = re.findall(r"[a-z]+", lower)
    syn_keys = list(CITY_SYNONYMS.keys())

    # Exact alias match first
    for tok in tokens:
        if tok in CITY_SYNONYMS:
            c = CITY_SYNONYMS[tok]
            if c not in found:
                found.append(c)

    # Fuzzy match for slight typos (e.g., "bengalru", "hyderabd", "mumbay", "gurgam")
    if not found or any(len(t) >= 6 for t in tokens):
        stop_words = {
            "orders", "order", "night", "revenue", "margin", "profit", "profitable",
            "average", "delivery", "customer", "customers", "repeat", "refund", "refunds",
            "discount", "discounts", "compare", "comparison", "weekly", "monthly",
            "weekend", "weekday", "highest", "lowest", "busiest", "store", "stores",
            "contribution", "experiment", "control", "treatment", "conversion", "forecast",
            "between", "during", "across", "before", "after", "launch", "minutes",
            "delayed", "ontime", "unique", "distinct", "number", "happens", "reduced",
            "reduce", "change", "changed", "trend", "trends", "percentage", "percent",
            "group", "groups", "significant", "statistical", "statistically", "different",
            "difference", "without", "history", "historical", "period", "analysis",
        }
        for tok in tokens:
            if len(tok) >= 6 and tok not in stop_words and tok not in CITY_SYNONYMS:
                matches = difflib.get_close_matches(tok, [k for k in syn_keys if len(k) >= 6], n=1, cutoff=0.80)
                if matches:
                    c = CITY_SYNONYMS[matches[0]]
                    if c not in found:
                        found.append(c)
    return found


def _extract_dates(text: str) -> tuple[tuple[dt.date, dt.date] | None, str | None]:
    """Parse explicit YYYY-MM-DD dates and detect invalid calendar dates."""
    raw_dates = ISO_DATE_RE.findall(text)
    if not raw_dates:
        return None, None
    parsed: list[dt.date] = []
    for ds in raw_dates:
        try:
            parsed.append(dt.date.fromisoformat(ds))
        except ValueError:
            return None, f"Invalid calendar date `{ds}`. Please use a valid date in `YYYY-MM-DD` format (dataset covers `2026-08-03` to `2026-11-22`)."
    if len(parsed) == 1:
        return (parsed[0], parsed[0]), None
    d1, d2 = min(parsed[0], parsed[1]), max(parsed[0], parsed[1])
    return (d1, d2), None


def _extract_metrics(q: str) -> list[str]:
    """Detect all requested metrics using phrase scoring + priority ordering."""
    # Check specific multi-word phrases first so e.g. "net gmv" beats "gmv" and "cm per order" beats "margin"
    hits: list[tuple[int, str]] = []

    def _add(m: str, priority: int) -> None:
        if m not in [h[1] for h in hits]:
            hits.append((priority, m))

    # High-precision checks
    if re.search(r"\b(repeat rate|repeat %|repeat percentage|retention rate)\b", q) or \
       re.search(r"\b(at least (?:two|2)|(?:two|2) or more|>=\s*2)\b.*\b(orders?|night)\b", q):
        _add("repeat_rate", 1)
    elif re.search(r"\b(repeat customers?|returning customers?|multi-order customers?)\b", q):
        _add("repeat_customers", 1)

    if re.search(r"\b(orders? per customer|avg orders? per customer|average number of orders per customer|order frequency|frequency per customer|orders? per user)\b", q):
        _add("orders_per_customer", 1)
    elif re.search(r"\b(unique customers?|distinct customers?|how many customers|active customers?|number of customers)\b", q):
        _add("unique_customers", 1)

    if re.search(r"\b(net gmv|gmv after refund|gmv minus refund|net sales)\b", q):
        _add("net_gmv", 1)
    if re.search(r"\b(refund rate|refund %|refund percentage)\b", q):
        _add("refund_rate", 1)
    elif re.search(r"\b(refunds?|refunded gmv|refund amount)\b", q) and "net_gmv" not in [h[1] for h in hits]:
        _add("refund_gmv", 2)

    if re.search(r"\b(aov|average order value|avg order value|average basket|basket size|ticket size|average gmv|avg gmv)\b", q):
        _add("aov", 1)
    if re.search(r"\b(net revenue|platform revenue|zippto revenue)\b", q):
        _add("net_revenue", 1)
    if re.search(r"\b(goods revenue|goods gross profit|gross profit)\b", q):
        _add("goods_revenue", 1)
    if re.search(r"\b(delivery fee revenue|delivery fees? collected|total delivery fee|delivery revenue)\b", q):
        _add("delivery_revenue", 1)
    elif re.search(r"\b(average delivery fee|avg delivery fee|delivery fee per order)\b", q):
        _add("avg_delivery_fee", 1)

    if re.search(r"\b(rider cost|rider expense|fleet cost)\b", q):
        _add("rider_cost", 1)
    if re.search(r"\b(packaging cost|packing cost|packaging expense)\b", q):
        _add("packaging_cost", 1)
    if re.search(r"\b(night store cost|dark store cost|fixed store cost|store cost)\b", q) and not re.search(r"\b(reduced?|cut|lower|decrease|if)\b", q):
        _add("night_store_cost", 1)

    if re.search(r"\b(before store|pre-?store|variable margin)\b", q):
        _add("cm_before_store", 1)
    if re.search(r"\b(loses? the most money|most negative|total loss|total profit|total cm|total contribution margin|cash burn|most money)\b", q):
        _add("contribution_margin", 1)
        _add("cm_per_order", 2)
    elif re.search(r"\b(contribution margin|cm per order|margin per order|margin|profitable|profitability|profit|unit economics)\b", q):
        _add("cm_per_order", 1)

    if re.search(r"\b(discounts?|promo discount|discount given)\b", q):
        _add("discount", 1)

    if re.search(r"\b(on[- ]?time|sla|within promised|punctual)\b", q):
        _add("on_time_rate", 1)
    if re.search(r"\b(late[- ]?delivery|late %|late percentage|delayed|missed sla|delay rate)\b", q):
        _add("late_rate", 1)
    if re.search(r"\b(delivery time|delivered minutes|average delivery time|delivery duration|how fast|speed|eta)\b", q):
        _add("delivery_time", 1)
    if re.search(r"\b(average delay|delay minutes|minutes late)\b", q):
        _add("delivery_delay", 1)

    # Gross GMV / sales / revenue (if not already satisfied by net_gmv / net_revenue / goods_revenue)
    existing = {h[1] for h in hits}
    if re.search(r"\b(gmv|sales|gross sales|total revenue|highest revenue|revenue)\b", q):
        if "net_gmv" not in existing and "net_revenue" not in existing and "goods_revenue" not in existing and "delivery_revenue" not in existing:
            _add("gmv", 2)
        elif re.search(r"\bgmv\b", q) and "net_gmv" not in existing and "aov" not in existing:
            _add("gmv", 2)

    # Orders count
    if re.search(r"\b(orders?|order volume|order count|busiest|transactions?)\b", q):
        # Avoid falsely adding order count when question is purely "average order value" or "orders per customer"
        cleaned_q = re.sub(r"\b(average order value|avg order value|orders? per customer|orders? per user|per order|repeat rate|repeat customers?)\b", "", q)
        if re.search(r"\b(orders?|order volume|order count|busiest|transactions?)\b", cleaned_q):
            _add("orders", 2)

    # If user mentions "frequency" with customers (e.g., "highest order frequency")
    if re.search(r"\b(order frequency|highest frequency|most frequent)\b", q) and "orders_per_customer" not in [h[1] for h in hits]:
        _add("orders", 1)

    # Sort by priority, preserve order
    hits.sort(key=lambda x: x[0])
    # Deduplicate keeping first occurrence
    out: list[str] = []
    for _, m in hits:
        if m not in out:
            out.append(m)
    return out


def _extract_dimensions(q: str) -> list[str]:
    """Detect requested GROUP BY dimensions."""
    dims: list[str] = []
    if re.search(r"\b(by city|per city|across all cities|across cities|every city|each city|which city|what city|cities)\b", q):
        dims.append("city")
    if re.search(r"\b(by store|per store|store[- ]?wise|which store|what store|stores|dark store)\b", q) and not re.search(r"\b(store cost|night store cost)\b", q):
        dims.append("store")
    if re.search(r"\b(which customers?|top customers?|by customer|per customer|highest order frequency.*customer|customers? have the highest)\b", q):
        dims.append("customer")
    if re.search(r"\b(which hour|by hour|hourly|hour[- ]?wise|per hour|what hour)\b", q):
        dims.append("hour")
    elif re.search(r"\b(hour band|time band)\b", q):
        dims.append("hour_band")
    if re.search(r"\b(week[- ]?by[- ]?week|weekly|by week|per week|each week|which week)\b", q):
        dims.append("week")
    if re.search(r"\b(monthly|by month|per month|which month|month[- ]?by[- ]?month)\b", q):
        dims.append("month")
    if re.search(r"\b(weekdays? (?:vs|versus|and|or|compared to) weekends?|weekends? (?:vs|versus|and|or|compared to) weekdays?)\b", q):
        dims.append("weekday_type")
    elif re.search(r"\b(day of the week|day of week|busiest day|which day|by day of week)\b", q):
        dims.append("day_of_week")
    if re.search(r"\b(night (?:vs|versus|and|compared to|or) day|day (?:vs|versus|and|compared to|or) night|night and day|day and night)\b", q):
        dims.append("day_part")
    if re.search(r"\b(by promo|promo[- ]?code|promo codes?)\b", q):
        dims.append("promo_code")
    if re.search(r"\b(treatment and control|free[- ]?delivery (?:vs|and|compared to) control|by experiment|experiment group)\b", q):
        dims.append("experiment_group")
    return dims


def parse_question(
    question: str,
    context: ConversationContext | None = None,
) -> QueryPlan:
    """Parse an open-ended natural-language question into a structured QueryPlan."""
    raw = (question or "").strip()
    if not raw:
        return QueryPlan(
            raw_question=raw,
            status="empty",
            intent="empty",
            error_detail="Please enter a question about Zippto Night Owl data.",
            suggested_questions=[
                "Which city has the highest number of night orders?",
                "Why are night orders losing money?",
                "Does free delivery increase night orders?",
            ],
        )

    # 1. Safety guard against destructive / raw SQL inputs
    if SQL_INJECTION_RE.search(raw):
        return QueryPlan(
            raw_question=raw,
            status="blocked",
            intent="unsafe_sql_blocked",
            error_detail=(
                "Destructive or raw SQL commands are blocked for security. "
                "Please ask your question in plain English (read-only analytics only)."
            ),
        )

    q = re.sub(r"\s+", " ", raw.lower()).strip()
    ctx = context or ConversationContext()

    # 2. Check invalid explicit calendar dates first
    explicit_dates, date_err = _extract_dates(raw)
    if date_err:
        return QueryPlan(
            raw_question=raw,
            status="unsupported",
            intent="invalid_date",
            invalid_date_error=date_err,
            error_detail=date_err,
        )

    # 3. Missing data / out-of-scope concepts
    for kw, reason in MISSING_DATA_CONCEPTS.items():
        if re.search(rf"\b{re.escape(kw)}s?\b", q):
            # Allow "margin" / "store cost" questions unless truly asking for rent/salary
            if kw == "traffic" and "delivery time" in q:
                continue
            return QueryPlan(
                raw_question=raw,
                status="missing_data",
                intent="missing_data",
                error_detail=reason,
                suggested_questions=[
                    "Which city generates the highest GMV?",
                    "Compare night and day delivery performance.",
                    "Why are night orders losing money?",
                ],
            )

    # 4. Special high-value analytical handlers
    if re.search(r"\b(what datasets?|what tables?|available (?:tables?|columns?|datasets?|schema)|show schema|data dictionary)\b", q):
        return QueryPlan(
            raw_question=raw,
            intent="schema_discovery",
            special_handler="schema_discovery",
            override_sidebar_cities=True,
            override_sidebar_dates=True,
            override_reason="Schema discovery inspects the full dataset structure.",
        )

    if re.search(r"\b(customer segment|segments?|which segment|order frequency tier|rfm|power users?)\b", q):
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else ("Day" if re.search(r"\bday(time)?\b", q) else None)
        return QueryPlan(
            raw_question=raw,
            intent="customer_segments",
            special_handler="customer_segments",
            metrics=["contribution_margin", "orders", "gmv"],
            cities=cities or None,
            day_part=day_part,
            time_scope="since_launch",
        )

    if re.search(r"\b(caused? the decline|why did .* (?:decline|drop|fall|decrease)|margin decline|driver.*decline|decompose.*margin|change in contribution margin)\b", q):
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else ("Day" if re.search(r"\bday(time)?\b", q) else None)
        return QueryPlan(
            raw_question=raw,
            intent="cm_decline_drivers",
            special_handler="cm_decline_drivers",
            metrics=["cm_per_order", "contribution_margin"],
            cities=cities or None,
            day_part=day_part or "Night",
            time_scope="since_launch",
        )

    if re.search(r"\b(relationship between|correlation between|correlate\w*|scatter|affect\w*.*profit\w*|impact of discount\w*)\b", q) and re.search(r"\bdiscount\w*", q) and re.search(r"\b(profit\w*|margin\w*|contribution\w*|cm)\b", q):
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else ("Day" if re.search(r"\bday(time)?\b", q) else None)
        return QueryPlan(
            raw_question=raw,
            intent="discount_vs_profit",
            special_handler="discount_vs_profit",
            metrics=["discount", "cm_per_order"],
            cities=cities or None,
            day_part=day_part,
            time_scope="since_launch" if day_part == "Night" else "all_time",
        )

    if re.search(r"\b(what (?:would )?happens? if|what if|simulate|scenario|if .* (?:increas\w*|decreas\w*|rise\w*|rose|drop\w*|cut\w*|reduc\w*|higher|lower))\b", q) and re.search(r"\b(delivery costs?|rider costs?|fleet costs?)\b", q):
        pct_match = PCT_RE.search(q)
        mag = float(pct_match.group(1)) / 100.0 if pct_match else 0.10
        mag = max(0.01, min(2.0, mag))
        is_decrease = bool(re.search(r"\b(decreas|reduc|cut|lower|drop|cheaper)\b", q))
        signed_pct = -mag if is_decrease else mag
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else ("Day" if re.search(r"\bday(time)?\b", q) else None)
        return QueryPlan(
            raw_question=raw,
            intent="what_if_rider_cost",
            special_handler="what_if_rider_cost",
            metrics=["contribution_margin", "cm_per_order", "rider_cost"],
            dimensions=["day_part"],
            cities=cities or None,
            day_part=day_part,
            time_scope="since_launch",
            rider_cost_change_pct=signed_pct,
        )

    if re.search(r"\b(before (?:vs|and|or) after launch|pre[- ]?launch (?:vs|and|or) post[- ]?launch|pre and post launch|before and after night)\b", q):
        cities = _extract_cities(raw)
        return QueryPlan(
            raw_question=raw,
            intent="before_after_launch",
            special_handler="before_after_launch",
            metrics=["orders", "gmv", "refund_gmv", "refund_rate", "aov", "cm_per_order", "contribution_margin"],
            cities=cities or None,
            time_scope="all_time",
            override_sidebar_dates=True,
            override_reason="Before vs After Launch compares Pre-Launch (W01–W08) against Post-Launch (W09–W16).",
        )

    if re.search(r"\b(how did you calculate|explain (?:the )?numbers|which records were included|which filters were applied|which sql|show (?:the )?sql|explain this result|explain that|where did (?:that|this) number come from)\b", q):
        return QueryPlan(
            raw_question=raw,
            intent="explain_previous",
            special_handler="explain_previous",
            follow_up_used=True,
        )

    if re.search(r"\b(business recommendation|recommend|what should (?:we|zippto|management) do|executive summary|ai insights|business insights|key insights|action plan)\b", q):
        cities = _extract_cities(raw)
        return QueryPlan(
            raw_question=raw,
            intent="business_recommendation",
            special_handler="business_recommendation",
            cities=cities or None,
            time_scope="since_launch",
        )

    if re.search(r"\b(weekly|week[- ]?by[- ]?week|wow)\b", q) and re.search(r"\b(growth|change|pct|percent|%)\b", q):
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else ("Day" if re.search(r"\bday(time)?\b", q) else None)
        m = _extract_metrics(q)
        primary = m[0] if m and m[0] in {"gmv", "net_gmv", "orders", "net_revenue", "contribution_margin"} else "gmv"
        return QueryPlan(
            raw_question=raw,
            intent="weekly_growth",
            special_handler="weekly_growth",
            metrics=[primary],
            dimensions=["week"],
            cities=cities or None,
            day_part=day_part,
            time_scope="all_time" if not day_part else "since_launch",
        )

    if re.search(r"\brepeat customers?\b", q) and re.search(r"\b(increas\w*|decreas\w*|grow\w*|trend\w*|over time|week\w*)\b", q):
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else None
        return QueryPlan(
            raw_question=raw,
            intent="repeat_trend",
            special_handler="repeat_trend",
            metrics=["repeat_rate", "repeat_customers"],
            dimensions=["week"],
            cities=cities or None,
            day_part=day_part,
            time_scope="since_launch",
        )

    if re.search(r"\b(why|reason|driver|explain why).*\b(night|late[- ]?night).*\b(los|unprofit|negative|burn|money|margin)\b", q) or \
       re.search(r"\bwhy are night orders (?:losing money|unprofitable)\b", q):
        return QueryPlan(
            raw_question=raw,
            intent="why_night_loses",
            special_handler="why_night_loses",
            metrics=["cm_per_order", "cm_before_store", "night_store_cost", "rider_cost"],
            day_part="Night",
            time_scope="since_launch",
        )

    if re.search(r"\b(what happens if|what if|simulate|scenario|if .* reduced|if .* cut|reduce .* store cost|lower .* store cost|cut .* store cost)\b", q) and "store" in q:
        pct_match = PCT_RE.search(q)
        reduction = float(pct_match.group(1)) / 100.0 if pct_match else 0.25
        reduction = max(0.05, min(1.0, reduction))
        return QueryPlan(
            raw_question=raw,
            intent="what_if_store_cost",
            special_handler="what_if_store_cost",
            metrics=["contribution_margin", "cm_per_order", "night_store_cost"],
            dimensions=["city"],
            day_part="Night",
            time_scope="since_launch",
            store_cost_reduction_pct=reduction,
        )

    if re.search(r"\b(forecast|predict|projection|next four weeks|next 4 weeks|next month|future demand|upcoming weeks)\b", q):
        cities = _extract_cities(raw)
        return QueryPlan(
            raw_question=raw,
            intent="demand_forecast",
            special_handler="forecast",
            metrics=["orders"],
            dimensions=["week"],
            cities=cities or None,
            day_part="Night",
            time_scope="since_launch",
            override_sidebar_dates=True,
            override_reason="Forecasting always trains on the full 8-week post-launch history (W09–W16).",
        )

    if re.search(r"\b(duplicates?|utc|timestamp|data quality|test orders?|cleaning|cleaned rows?|raw rows?)\b", q):
        dq_focus = "all"
        if re.search(r"\bduplicates?\b", q) and not re.search(r"\butc\b", q):
            dq_focus = "duplicates"
        elif re.search(r"\b(utc|timestamp)\b", q) and not re.search(r"\bduplicates?\b", q):
            dq_focus = "utc"
        elif re.search(r"\btest orders?\b", q):
            dq_focus = "test"
        return QueryPlan(
            raw_question=raw,
            intent=f"data_quality_{dq_focus}" if dq_focus != "all" else "data_quality",
            special_handler="data_quality",
            override_sidebar_cities=True,
            override_sidebar_dates=True,
            override_reason="Data-quality audit counts apply globally to raw orders.csv.",
        )

    if re.search(r"\b(percentage|percent|%|share|proportion)\b", q) and re.search(r"\b(night|late[- ]?night|midnight)\b", q) and not re.search(r"\b(repeat|refund|on[- ]?time|late|margin|discount|customer|at least)\b", q):
        cities = _extract_cities(raw)
        return QueryPlan(
            raw_question=raw,
            intent="night_order_share",
            special_handler="night_order_share",
            metrics=["orders"],
            dimensions=["day_part"],
            cities=cities or None,
            time_scope="since_launch",
        )

    if re.search(r"\b(first four weeks|first 4 weeks|early weeks)\b", q) and re.search(r"\b(last four weeks|last 4 weeks|recent weeks)\b", q):
        cities = _extract_cities(raw)
        day_part = "Night" if re.search(r"\b(night|late[- ]?night|midnight)\b", q) else ("Day" if re.search(r"\bday(time)?\b", q) else None)
        return QueryPlan(
            raw_question=raw,
            intent="first_vs_last_4w",
            special_handler="first_vs_last_4w",
            metrics=_extract_metrics(q) or ["orders", "gmv", "cm_per_order"],
            cities=cities or None,
            day_part=day_part,
            time_scope="since_launch",
        )

    if re.search(r"\b(novelty|week by week.*lift|decay|free delivery.*over time)\b", q):
        return QueryPlan(
            raw_question=raw,
            intent="experiment_novelty",
            special_handler="novelty",
            metrics=["orders"],
            dimensions=["week", "experiment_group"],
            day_part="Night",
            time_scope="since_launch",
        )

    if re.search(r"\b(free[- ]?delivery|experiment|treatment|control|a/b test|ab test|statistically significant|p[- ]?value|waiv|conversion rate)\b", q) and not re.search(r"\b(promo|save15|night15)\b", q):
        cities = _extract_cities(raw)
        return QueryPlan(
            raw_question=raw,
            intent="experiment_analysis",
            special_handler="experiment",
            metrics=_extract_metrics(q) or ["orders", "contribution_margin"],
            dimensions=["experiment_group"],
            cities=cities or None,
            day_part="Night",
            time_scope="since_launch",
        )

    if re.search(r"\b(do night customers.*day|night customers.*also order.*day|daytime spillover|daytime halo|non[- ]?night|cohort)\b", q):
        cities = _extract_cities(raw)
        return QueryPlan(
            raw_question=raw,
            intent="night_day_cohorts",
            special_handler="night_day_cohorts",
            metrics=["orders_per_customer", "gmv"],
            cities=cities or None,
            time_scope="since_launch",
        )

    # 5. General semantic extraction (metrics, dimensions, filters, sorting, follow-ups)
    metrics = _extract_metrics(q)
    dims = _extract_dimensions(q)
    cities = _extract_cities(raw)
    stores = [m.upper() for m in STORE_ID_RE.findall(raw)]
    promo_codes = [p.upper() for p in re.findall(r"\b(save15|night15)\b", q)]

    # Day / Night window (unless comparing Night vs Day as a dimension)
    day_part: str | None = None
    if "day_part" not in dims:
        if re.search(r"\b(night|late[- ]?night|midnight|00[: ]?00|after midnight)\b", q):
            day_part = "Night"
        elif re.search(r"\b(daytime|day orders?|during the day|day delivery|day profit)\b", q):
            day_part = "Day"

    # Weekday / Weekend filter
    weekday_type: str | None = None
    if "weekday_type" not in dims:
        if re.search(r"\bweekends?\b", q):
            weekday_type = "Weekend"
        elif re.search(r"\bweekdays?\b", q):
            weekday_type = "Weekday"

    # Months filter
    months = []
    for m_tok, m_num in MONTH_MAP.items():
        if re.search(rf"\b{m_tok}\b", q) and m_num not in months:
            months.append(m_num)

    # Time scope & overrides
    override_cities = bool(re.search(r"\b(all cities|across all cities|every city|all 4 cities|all four cities)\b", q))
    override_dates = bool(re.search(r"\b(all 16 weeks|full history|entire dataset|historical|all time|overall 16 weeks)\b", q))
    override_reasons = []
    if override_cities:
        override_reasons.append("user explicitly requested all cities")
    if override_dates:
        override_reasons.append("user explicitly requested the full 16-week history")

    time_scope: str | None = None
    if re.search(r"\b(all 16 weeks|full history|entire dataset|all time|overall 16 weeks)\b", q) or months:
        time_scope = "all_time"
    elif re.search(r"\b(pre[- ]?launch|before launch|first 8 weeks|w1[- ]?w8)\b", q):
        time_scope = "pre_launch"
    elif re.search(r"\b(since launch|post[- ]?launch|after launch|last 8 weeks)\b", q) or day_part == "Night":
        time_scope = "since_launch"

    # Experiment group filter (if user asks specifically for one group)
    exp_group: str | None = None
    if "experiment_group" not in dims:
        if re.search(r"\b(only control|control group only|in control)\b", q):
            exp_group = "control"
        elif re.search(r"\b(only free delivery|free delivery users? only)\b", q):
            exp_group = "free_delivery"

    # Hours filter (e.g., "at 2 am" or "hour 1")
    hours: list[int] | None = None
    hm = re.search(r"\b(?:hour|at)\s+(\d{1,2})\s*(am|pm)?\b", q)
    if hm and "hour" not in dims:
        h = int(hm.group(1))
        ampm = hm.group(2)
        if ampm == "pm" and h < 12:
            h += 12
        elif ampm == "am" and h == 12:
            h = 0
        if 0 <= h <= 23:
            hours = [h]

    # Follow-up detection ("what about its profitability?", "compare it with Mumbai", "and for day?", "by hour?")
    is_follow_up = bool(
        re.search(r"\b(what about|how about|and for|its |it with|compare it|same for|show that|that by|those|their)\b", q)
    ) and (ctx.last_top_entity is not None or ctx.last_metrics or ctx.last_cities)

    follow_up_used = False
    if is_follow_up:
        follow_up_used = True
        # Pronoun "it" / "its" refers to last top entity (e.g., Bengaluru)
        if re.search(r"\b(its|it)\b", q) and ctx.last_top_entity:
            if ctx.last_top_entity_dim == "city" and ctx.last_top_entity not in cities:
                cities.append(ctx.last_top_entity)
            elif ctx.last_top_entity_dim == "store" and ctx.last_top_entity not in stores:
                stores.append(ctx.last_top_entity)
        # Inherit day_part & time_scope if user didn't specify a new one
        if day_part is None and "day_part" not in dims and ctx.last_day_part:
            day_part = ctx.last_day_part
        if time_scope is None and ctx.last_time_scope:
            time_scope = ctx.last_time_scope
        # Inherit metrics if user only changed dimension/filter (e.g., "and by hour?", "compare it with Mumbai")
        if not metrics and ctx.last_metrics:
            metrics = list(ctx.last_metrics)
        # Inherit cities if user only changed metric (e.g., "what about its profitability?")
        if not cities and not dims and ctx.last_cities:
            cities = list(ctx.last_cities)
        # If user asks "compare it with Mumbai" -> make city the comparison dimension!
        if re.search(r"\bcompare\b", q) and len(cities) >= 2 and "city" not in dims:
            dims.append("city")

    # Explicit multi-city comparison with NO metric -> handle ambiguity cleanly!
    is_comparison = bool(re.search(r"\b(compare|comparison|vs|versus|difference between|between|for night and day|night and day)\b", q)) or len(cities) >= 2 or ("day_part" in dims)
    if is_comparison and len(cities) >= 2 and not metrics and not follow_up_used:
        return QueryPlan(
            raw_question=raw,
            status="ambiguous",
            intent="ambiguous_comparison",
            cities=cities,
            dimensions=["city"],
            clarification_question=(
                f"You asked to compare **{' and '.join(cities)}** — which metric would you like to compare? "
                f"For example: **orders**, **GMV**, **net GMV**, **AOV**, **contribution margin**, or **on-time delivery %**."
            ),
            suggested_questions=[
                f"Compare {' and '.join(cities)} sales and orders.",
                f"Compare {' and '.join(cities)} contribution margin at night.",
                f"Compare {' and '.join(cities)} AOV and on-time delivery.",
            ],
        )

    # Multi-city comparison automatically groups by city
    if len(cities) >= 2 and "city" not in dims:
        dims.insert(0, "city")

    # Purely ambiguous one-word prompts
    if not metrics and not dims and not stores and not cities:
        return QueryPlan(
            raw_question=raw,
            status="ambiguous",
            intent="unclear_question",
            clarification_question=(
                "I'm not sure which metric you want to analyze. Could you clarify whether you're asking about "
                "**order volume**, **GMV/sales**, **AOV**, **contribution margin/profitability**, "
                "**repeat rate**, **delivery SLA**, or the **free-delivery experiment**?"
            ),
            suggested_questions=[
                "Which city has the highest number of night orders?",
                "Which city loses the most money at night?",
                "Show weekly order trends.",
                "What is the average delivery time?",
            ],
        )

    # Always include GMV and Refunded GMV alongside Refund Rate for full transparency
    if "refund_rate" in metrics:
        for extra_m in ("refund_gmv", "gmv"):
            if extra_m not in metrics:
                metrics.append(extra_m)

    # Check broad "Compare Night and Day" -> full comparative matrix when user asks generally or about profitability
    if "day_part" in dims and re.search(r"\b(compare|vs|versus|and)\b", q) and not cities and not stores:
        if len(metrics) == 0 or (metrics == ["cm_per_order"] and "profitability" in q) or (len(metrics) == 1 and metrics[0] in {"orders", "gmv"} and "profit" not in q and "refund" not in q and "aov" not in q and "time" not in q and "on_time" not in q):
            metrics = ["orders", "gmv", "refund_gmv", "refund_rate", "aov", "on_time_rate", "cm_per_order", "contribution_margin"]
            if "profitability" in q:
                metrics = ["cm_per_order", "contribution_margin", "orders", "gmv", "refund_gmv", "refund_rate", "aov"]

    # Default metric if only dimension specified (e.g., "show orders by city" already has metric; "compare weekday and weekend" -> orders & gmv)
    if not metrics:
        metrics = ["orders", "gmv"]

    # Special case: "Which customers are repeat customers?"
    if "customer" in dims and "repeat" in q and "orders" not in metrics:
        metrics = ["orders", "gmv"]

    # Detect sort direction & ranking
    is_ranking = bool(re.search(r"\b(highest|lowest|most|least|best|worst|top|bottom|busiest|largest|smallest|slowest|fastest|rank|peak|negative|loses?|loss)\b", q))
    sort_dir = "desc"
    if re.search(r"\b(lowest|least|worst|bottom|smallest|fewest|most negative|slowest|minimum|min\b|loses?\s+the\s+most|biggest\s+loss|largest\s+loss|highest\s+loss|most\s+loss|burning\s+the\s+most)\b", q):
        sort_dir = "asc"
    # For latency/late rate/refunds, "best" means lowest (asc)!
    primary_metric = metrics[0]
    if primary_metric in {"delivery_time", "late_rate", "refund_rate", "delivery_delay"}:
        if re.search(r"\b(best|fastest|quickest)\b", q):
            sort_dir = "asc"
        elif re.search(r"\b(highest|worst|slowest|most)\b", q):
            sort_dir = "desc"

    # Limit (Top N / Bottom N)
    limit: int | None = None
    top_m = TOP_N_RE.search(q)
    if top_m:
        word, num = top_m.group(1).lower(), int(top_m.group(2))
        limit = max(1, min(50, num))
        if word in {"bottom", "worst"}:
            sort_dir = "asc"
        elif word in {"top", "best"} and primary_metric not in {"delivery_time", "late_rate", "refund_rate"}:
            sort_dir = "desc"
    elif "customer" in dims:
        limit = 15  # default top-15 anonymized customer table

    # Repeat-rate overview if asking "repeat rate" without explicit grouping
    if metrics[0] == "repeat_rate" and not dims and not cities and not stores:
        return QueryPlan(
            raw_question=raw,
            intent="repeat_overview",
            special_handler="repeat_overview",
            metrics=["repeat_rate", "repeat_customers", "unique_customers"],
            day_part=day_part or "Night",
            time_scope=time_scope or "since_launch",
            follow_up_used=follow_up_used,
        )

    # Smart default time scope: night metrics always post-launch (0 night orders pre-launch!)
    if time_scope is None:
        if day_part == "Night" or "day_part" in dims or primary_metric in {"cm_per_order", "contribution_margin", "night_store_cost"}:
            time_scope = "since_launch"
        else:
            time_scope = "all_time"

    # Share percentage hint
    is_pct_share = bool(re.search(r"\b(share|percentage share|% share|proportion)\b", q))

    # Avoid unnecessary override when user didn't ask for all cities
    return QueryPlan(
        raw_question=raw,
        status="ok",
        intent="dynamic_query",
        metrics=metrics,
        dimensions=dims,
        cities=cities or None,
        stores=stores or None,
        day_part=day_part,
        time_scope=time_scope,
        months=months or None,
        weekday_type=weekday_type,
        promo_codes=promo_codes or None,
        experiment_group=exp_group,
        explicit_date_range=explicit_dates,
        hours=hours,
        sort_by=primary_metric,
        sort_dir=sort_dir,
        limit=limit,
        is_comparison=is_comparison,
        is_ranking=is_ranking,
        is_pct_share=is_pct_share,
        override_sidebar_cities=override_cities or bool(cities),
        override_sidebar_dates=override_dates or bool(explicit_dates) or bool(months),
        override_reason="; ".join(override_reasons) if override_reasons else (
            f"user explicitly named {', '.join(cities)}" if cities else (
                f"user explicitly specified date/month filter" if (explicit_dates or months) else ""
            )
        ),
        follow_up_used=follow_up_used,
    )
