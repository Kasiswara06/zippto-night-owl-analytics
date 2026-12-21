"""Schema allowlist, metric definitions, dimension metadata, and SQL safety guard."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# Actual verified columns of processed datasets (inspected directly from CSVs)
ALLOWED_TABLES: dict[str, set[str]] = {
    "orders_cleaned": {
        "order_id", "customer_id", "store_id", "rider_id", "city", "created_at",
        "source_system", "status", "gmv", "discount", "delivery_fee", "promo_code",
        "promised_minutes", "delivered_minutes", "is_test", "city_raw", "created_at_ist",
        "was_utc", "refund_gmv", "refund_count", "has_refund", "net_gmv", "night_enabled",
        "signup_date", "experiment_group", "assigned_at", "order_date", "hour_ist",
        "day_of_week", "is_weekend", "is_night", "day_part", "since_launch", "period",
        "week_num", "week_label", "post_launch_week", "week_start_date", "hour_band",
        "is_on_time", "delivery_delay_min", "rider_cost", "goods_after_discount",
        "goods_revenue", "delivery_revenue", "net_revenue", "packaging_cost",
        "night_store_cost_allocated", "cm_before_store_cost", "contribution_margin",
    },
    "experiment_assignment": {"customer_id", "experiment_group", "assigned_at"},
    "store_night_costs": {
        "store_id", "order_date", "city", "night_orders", "night_store_cost",
        "zero_order_night", "cost_per_order_allocated",
    },
    "customers": {"customer_id", "city", "signup_date"},
}

CANONICAL_CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]

CITY_SYNONYMS: dict[str, str] = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "bengluru": "Bengaluru", "bengalru": "Bengaluru", "bengalore": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai", "mum": "Mumbai", "mumbay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram", "gur": "Gurugram", "gurgam": "Gurugram",
    "gurugran": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad", "hyderbad": "Hyderabad",
    "hyderabd": "Hyderabad", "hydrabad": "Hyderabad",
}

MONTH_MAP: dict[str, int] = {
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
}
MONTH_NAMES: dict[int, str] = {8: "August 2026", 9: "September 2026", 10: "October 2026", 11: "November 2026"}

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

FORBIDDEN_SQL_PATTERNS = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|grant|revoke|create|replace|exec|execute|shutdown|pragma|attach|detach|copy)\b",
    re.IGNORECASE,
)


def validate_sql_safety(sql: str) -> bool:
    """Ensure generated SQL is strictly read-only (SELECT/WITH only)."""
    stripped = re.sub(r"--.*$", "", sql, flags=re.MULTILINE).strip()
    if not stripped:
        return False
    first_word = stripped.split()[0].upper()
    if first_word not in {"SELECT", "WITH"}:
        return False
    return FORBIDDEN_SQL_PATTERNS.search(stripped) is None


@dataclass(frozen=True)
class MetricDef:
    key: str
    label: str
    sql_expr: str
    fmt: str  # "int" | "inr" | "inr2" | "pct" | "float2" | "float4"
    higher_is_better: bool = True
    is_profitability: bool = False
    synonyms: tuple[str, ...] = ()
    description: str = ""


METRIC_CATALOG: dict[str, MetricDef] = {
    "orders": MetricDef(
        key="orders",
        label="Delivered Orders",
        sql_expr="COUNT(order_id)",
        fmt="int",
        synonyms=("orders", "order count", "order volume", "number of orders", "how many orders", "volume", "busiest", "transactions"),
        description="Count of cleaned, non-test, delivered orders.",
    ),
    "unique_customers": MetricDef(
        key="unique_customers",
        label="Unique Customers",
        sql_expr="COUNT(DISTINCT customer_id)",
        fmt="int",
        synonyms=("unique customers", "distinct customers", "how many customers", "customers placed orders", "active customers", "users", "buyers"),
        description="Distinct customer IDs with at least one delivered order.",
    ),
    "orders_per_customer": MetricDef(
        key="orders_per_customer",
        label="Orders per Customer",
        sql_expr="COUNT(order_id)::numeric / NULLIF(COUNT(DISTINCT customer_id), 0)",
        fmt="float2",
        synonyms=("orders per customer", "average orders per customer", "order frequency", "frequency per customer", "orders per user"),
        description="Total delivered orders divided by distinct active customers.",
    ),
    "repeat_customers": MetricDef(
        key="repeat_customers",
        label="Repeat Customers",
        sql_expr="COUNT(*) FILTER (WHERE cust_orders >= 2)",
        fmt="int",
        synonyms=("repeat customers", "returning customers", "loyal customers", "multi-order customers"),
        description="Distinct customers who placed 2 or more delivered orders in the selected window.",
    ),
    "repeat_rate": MetricDef(
        key="repeat_rate",
        label="Repeat Rate (%)",
        sql_expr="100.0 * COUNT(*) FILTER (WHERE cust_orders >= 2) / NULLIF(COUNT(*), 0)",
        fmt="pct",
        synonyms=("repeat rate", "repeat percentage", "retention rate", "returning rate", "repeat buyer"),
        description="% of active customers placing 2 or more delivered orders in the selected window.",
    ),
    "gmv": MetricDef(
        key="gmv",
        label="Gross GMV (₹)",
        sql_expr="SUM(gmv)",
        fmt="inr",
        synonyms=("gmv", "gross gmv", "gross merchandise value", "sales", "total sales", "gross sales", "top line", "revenue", "highest sales", "highest revenue"),
        description="Total original delivered-order GMV before discounts and refunds.",
    ),
    "net_gmv": MetricDef(
        key="net_gmv",
        label="Net GMV (₹)",
        sql_expr="SUM(net_gmv)",
        fmt="inr",
        synonyms=("net gmv", "gmv after refunds", "gmv minus refunds", "net sales"),
        description="Gross GMV minus matched refunded GMV.",
    ),
    "refund_gmv": MetricDef(
        key="refund_gmv",
        label="Refunded GMV (₹)",
        sql_expr="SUM(refund_gmv)",
        fmt="inr",
        higher_is_better=False,
        synonyms=("refund amount", "refunded gmv", "total refunds", "refunds in rupees"),
        description="Total INR value of matched refunds linked to original delivered orders.",
    ),
    "refund_rate": MetricDef(
        key="refund_rate",
        label="Refund Rate (%)",
        sql_expr="100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0)",
        fmt="pct",
        higher_is_better=False,
        synonyms=("refund rate", "refund percentage", "refund %", "refunds rate"),
        description="Refunded GMV as a percentage of original delivered GMV (attributed to original order window).",
    ),
    "discount": MetricDef(
        key="discount",
        label="Total Discounts (₹)",
        sql_expr="SUM(discount)",
        fmt="inr",
        higher_is_better=False,
        synonyms=("discount", "discounts", "promo discount", "total discount", "discount given"),
        description="Total order-level promo discounts applied.",
    ),
    "aov": MetricDef(
        key="aov",
        label="Average Order Value (₹)",
        sql_expr="AVG(gmv)",
        fmt="inr2",
        synonyms=("aov", "average order value", "avg order value", "average basket", "basket size", "ticket size", "avg gmv", "average gmv"),
        description="Mean gross GMV per delivered order.",
    ),
    "net_revenue": MetricDef(
        key="net_revenue",
        label="Net Revenue (₹)",
        sql_expr="SUM(net_revenue)",
        fmt="inr",
        synonyms=("net revenue", "platform revenue", "zippto revenue", "take rate revenue"),
        description="22% of (GMV - discount) + delivery fee actually charged.",
    ),
    "goods_revenue": MetricDef(
        key="goods_revenue",
        label="Goods Gross Profit (₹)",
        sql_expr="SUM(goods_revenue)",
        fmt="inr",
        synonyms=("goods revenue", "goods gross profit", "gross profit", "product margin"),
        description="22% gross margin on discounted goods value (GMV - discount).",
    ),
    "delivery_revenue": MetricDef(
        key="delivery_revenue",
        label="Delivery Fee Revenue (₹)",
        sql_expr="SUM(delivery_revenue)",
        fmt="inr",
        synonyms=("delivery revenue", "delivery fee revenue", "delivery fees collected", "total delivery fee"),
        description="Sum of delivery fees actually charged after waivers.",
    ),
    "avg_delivery_fee": MetricDef(
        key="avg_delivery_fee",
        label="Avg Delivery Fee (₹)",
        sql_expr="AVG(delivery_fee)",
        fmt="inr2",
        synonyms=("average delivery fee", "avg delivery fee", "delivery fee per order"),
        description="Mean delivery fee charged per delivered order.",
    ),
    "rider_cost": MetricDef(
        key="rider_cost",
        label="Rider Cost (₹)",
        sql_expr="SUM(rider_cost)",
        fmt="inr",
        higher_is_better=False,
        synonyms=("rider cost", "rider expense", "delivery cost", "fleet cost"),
        description="Total rider delivery cost based on hourly cost sheet (₹58 night, ₹42 shoulder, ₹34 day).",
    ),
    "packaging_cost": MetricDef(
        key="packaging_cost",
        label="Packaging Cost (₹)",
        sql_expr="SUM(packaging_cost)",
        fmt="inr",
        higher_is_better=False,
        synonyms=("packaging cost", "packaging expense", "packing cost"),
        description="Packaging expense at ₹7 per delivered order.",
    ),
    "night_store_cost": MetricDef(
        key="night_store_cost",
        label="Night Store Cost (₹)",
        sql_expr="SUM(night_store_cost_allocated)",
        fmt="inr",
        higher_is_better=False,
        synonyms=("store cost", "night store cost", "dark store cost", "fixed store cost"),
        description="Allocated fixed night store cost (₹2,300/night across all night-enabled stores).",
    ),
    "cm_before_store": MetricDef(
        key="cm_before_store",
        label="CM Before Store Cost (₹/order)",
        sql_expr="AVG(cm_before_store_cost)",
        fmt="inr2",
        is_profitability=True,
        synonyms=("pre-store", "before store cost", "variable margin", "cm before store", "cm pre store"),
        description="Net revenue minus rider cost minus ₹7 packaging per order (excludes fixed store cost).",
    ),
    "contribution_margin": MetricDef(
        key="contribution_margin",
        label="Total Contribution Margin (₹)",
        sql_expr="SUM(contribution_margin)",
        fmt="inr",
        is_profitability=True,
        synonyms=("total contribution margin", "total profit", "total loss", "total cm", "loses the most money", "most money", "cash burn", "overall profit", "profitability"),
        description="Fully loaded total contribution margin after rider, packaging, and allocated night store costs.",
    ),
    "cm_per_order": MetricDef(
        key="cm_per_order",
        label="CM per Order (₹)",
        sql_expr="AVG(contribution_margin)",
        fmt="inr2",
        is_profitability=True,
        synonyms=("contribution margin", "cm per order", "margin per order", "margin", "profit per order", "unit margin", "profitable", "most profitable", "least profitable", "unit economics"),
        description="Mean fully loaded contribution margin per delivered order.",
    ),
    "delivery_time": MetricDef(
        key="delivery_time",
        label="Avg Delivery Time (min)",
        sql_expr="AVG(delivered_minutes)",
        fmt="float2",
        higher_is_better=False,
        synonyms=("delivery time", "average delivery time", "delivered minutes", "delivery duration", "how fast", "delivery speed", "eta"),
        description="Mean actual delivery duration in minutes.",
    ),
    "on_time_rate": MetricDef(
        key="on_time_rate",
        label="On-Time Delivery (%)",
        sql_expr="100.0 * AVG(CASE WHEN is_on_time THEN 1 ELSE 0 END)",
        fmt="pct",
        synonyms=("on-time", "on time", "sla", "punctuality", "timely delivery", "within promised"),
        description="% of delivered orders arriving within promised minutes (delivered_minutes <= promised_minutes).",
    ),
    "late_rate": MetricDef(
        key="late_rate",
        label="Late Delivery (%)",
        sql_expr="100.0 * AVG(CASE WHEN NOT is_on_time THEN 1 ELSE 0 END)",
        fmt="pct",
        higher_is_better=False,
        synonyms=("late delivery", "late percentage", "late %", "delayed orders", "missed sla", "delay rate"),
        description="% of delivered orders arriving strictly after promised minutes.",
    ),
    "delivery_delay": MetricDef(
        key="delivery_delay",
        label="Avg Delay vs Promise (min)",
        sql_expr="AVG(delivery_delay_min)",
        fmt="float2",
        higher_is_better=False,
        synonyms=("average delay", "delay minutes", "minutes late"),
        description="Mean (delivered_minutes - promised_minutes); negative means early.",
    ),
}


@dataclass(frozen=True)
class DimensionDef:
    key: str
    col: str
    label: str
    sql_expr: str


DIMENSION_CATALOG: dict[str, DimensionDef] = {
    "city": DimensionDef("city", "city", "City", "city"),
    "store": DimensionDef("store", "store_id", "Store", "store_id"),
    "customer": DimensionDef("customer", "customer_id", "Customer (Anonymized)", "customer_id"),
    "hour": DimensionDef("hour", "hour_ist", "Hour (IST)", "hour_ist"),
    "hour_band": DimensionDef("hour_band", "hour_band", "Hour Band (IST)", "hour_band"),
    "day_part": DimensionDef("day_part", "day_part", "Day / Night", "day_part"),
    "week": DimensionDef("week", "week_label", "Week", "week_label"),
    "month": DimensionDef("month", "month_label", "Month", "TO_CHAR(order_date, 'YYYY-MM')"),
    "day_of_week": DimensionDef("day_of_week", "day_of_week", "Day of Week", "day_of_week"),
    "weekday_type": DimensionDef("weekday_type", "weekday_type", "Weekday / Weekend", "CASE WHEN is_weekend THEN 'Weekend' ELSE 'Weekday' END"),
    "period": DimensionDef("period", "period", "Period", "period"),
    "experiment_group": DimensionDef("experiment_group", "experiment_group", "Experiment Group", "experiment_group"),
    "promo_code": DimensionDef("promo_code", "promo_code_clean", "Promo Code", "COALESCE(promo_code, 'No Promo')"),
    "night_enabled": DimensionDef("night_enabled", "night_enabled", "Night-Enabled Store", "night_enabled"),
}

# Concepts genuinely absent from the Zippto Night Owl dataset
MISSING_DATA_CONCEPTS: dict[str, str] = {
    "sku": "Product/SKU-level data (items, categories, stockouts, or basket contents) is not in this dataset.",
    "product": "Product/SKU-level data (items, categories, stockouts, or basket contents) is not in this dataset.",
    "category": "Product category breakdowns are not present in `orders.csv`.",
    "item": "Individual cart items are not present in `orders.csv` — only order-level GMV is recorded.",
    "inventory": "Dark-store inventory / stockout logs are not available in this dataset.",
    "weather": "Weather / rainfall data is not included in the Zippto Night Owl dataset.",
    "traffic": "Road traffic / congestion data is not included (only promised and actual delivery minutes).",
    "rating": "Customer ratings, reviews, CSAT, or NPS scores are not available in this dataset.",
    "nps": "NPS / customer satisfaction surveys are not included in this dataset.",
    "review": "Customer reviews or support ticket text are not included in this dataset.",
    "marketing": "Marketing spend, ad impressions, or customer acquisition cost (CAC) are not in the dataset.",
    "cac": "Customer acquisition cost (CAC) is not included in this dataset.",
    "ltv": "Long-term customer lifetime value (beyond the 16-week observation window) cannot be observed directly; only 8 post-launch weeks exist.",
    "salary": "Employee/rider salaries are not included; rider cost is modeled via `cost_rider_by_hour.csv`.",
    "rent": "Individual store rent breakdowns are not included; fixed night store cost is ₹2,300/store-night.",
    "age": "Customer demographic attributes (age, gender, income, email, phone, address) are not stored (privacy-safe anonymized IDs only).",
    "gender": "Customer demographic attributes (age, gender, income) are not available.",
    "email": "Personal contact information (email, phone, address) is intentionally excluded from this dataset.",
    "phone": "Personal contact information (phone, email, address) is intentionally excluded from this dataset.",
    "address": "Customer street addresses / GPS coordinates are not available.",
    "competitor": "Competitor pricing or market-share data (e.g., Blinkit, Zepto, Instamart) is not in this dataset.",
    "platform": "Device/OS breakdown (iOS vs Android) is not recorded — `source_system` only tracks `app` vs `legacy_pos`.",
    "payment": "Payment method (UPI, card, COD) is not included in `orders.csv`.",
}
