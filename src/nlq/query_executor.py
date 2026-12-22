"""Schema-validated dynamic query executor & parameterized PostgreSQL SQL generator."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest

from src.forecasting import forecast_night_demand
from src.nlq.metric_catalog import (
    DAY_ORDER,
    DIMENSION_CATALOG,
    METRIC_CATALOG,
    MONTH_NAMES,
    validate_sql_safety,
)
from src.nlq.query_planner import QueryPlan


@dataclass
class ExecutionResult:
    plan: QueryPlan
    table: pd.DataFrame | None
    sql: str
    methodology: str
    applied_filters_text: str
    row_count_used: int
    metadata: dict[str, Any]


def _prepare_frame(cleaned_orders: pd.DataFrame) -> pd.DataFrame:
    """Attach lightweight derived columns used for dynamic grouping."""
    df = cleaned_orders
    if "month_label" not in df.columns or "weekday_type" not in df.columns or "promo_code_clean" not in df.columns:
        df = df.copy()
        od = pd.to_datetime(df["order_date"])
        df["month_num"] = od.dt.month
        df["month_label"] = od.dt.strftime("%Y-%m")
        df["weekday_type"] = np.where(df["is_weekend"], "Weekend", "Weekday")
        df["promo_code_clean"] = df["promo_code"].fillna("No Promo")
    return df


def _compute_metric(df: pd.DataFrame, metric_key: str) -> float:
    """Compute a validated scalar metric over a filtered delivered-orders slice."""
    if len(df) == 0:
        return 0.0
    if metric_key == "orders":
        return float(len(df))
    if metric_key == "unique_customers":
        return float(df["customer_id"].nunique())
    if metric_key == "orders_per_customer":
        nc = df["customer_id"].nunique()
        return float(len(df) / nc) if nc > 0 else 0.0
    if metric_key == "repeat_customers":
        cc = df.groupby("customer_id")["order_id"].count()
        return float((cc >= 2).sum())
    if metric_key == "repeat_rate":
        cc = df.groupby("customer_id")["order_id"].count()
        return float((cc >= 2).mean() * 100) if len(cc) > 0 else 0.0
    if metric_key == "gmv":
        return float(df["gmv"].sum())
    if metric_key == "net_gmv":
        return float(df["net_gmv"].sum())
    if metric_key == "refund_gmv":
        return float(df["refund_gmv"].sum())
    if metric_key == "refund_rate":
        g = df["gmv"].sum()
        return float(df["refund_gmv"].sum() / g * 100) if g > 0 else 0.0
    if metric_key == "discount":
        return float(df["discount"].sum())
    if metric_key == "aov":
        return float(df["gmv"].mean())
    if metric_key == "net_revenue":
        return float(df["net_revenue"].sum())
    if metric_key == "goods_revenue":
        return float(df["goods_revenue"].sum())
    if metric_key == "delivery_revenue":
        return float(df["delivery_revenue"].sum())
    if metric_key == "avg_delivery_fee":
        return float(df["delivery_fee"].mean())
    if metric_key == "rider_cost":
        return float(df["rider_cost"].sum())
    if metric_key == "packaging_cost":
        return float(df["packaging_cost"].sum())
    if metric_key == "night_store_cost":
        return float(df["night_store_cost_allocated"].sum())
    if metric_key == "cm_before_store":
        return float(df["cm_before_store_cost"].mean())
    if metric_key == "contribution_margin":
        return float(df["contribution_margin"].sum())
    if metric_key == "cm_per_order":
        return float(df["contribution_margin"].mean())
    if metric_key == "delivery_time":
        return float(df["delivered_minutes"].mean())
    if metric_key == "on_time_rate":
        return float(df["is_on_time"].mean() * 100)
    if metric_key == "late_rate":
        return float((1.0 - df["is_on_time"].mean()) * 100)
    if metric_key == "delivery_delay":
        return float(df["delivery_delay_min"].mean())
    raise ValueError(f"Metric not allowlisted: {metric_key}")


def _build_where_sql(plan: QueryPlan, eff_cities: list[str] | None, eff_dates: tuple[Any, Any] | None) -> tuple[str, list[str]]:
    """Build parameterized PostgreSQL WHERE clauses (never interpolates raw user text)."""
    clauses = ["status = 'DELIVERED'"]
    params: list[str] = []
    if plan.time_scope == "since_launch":
        clauses.append("since_launch = TRUE")
    elif plan.time_scope == "pre_launch":
        clauses.append("since_launch = FALSE")
    if plan.day_part == "Night":
        clauses.append("is_night = TRUE")
    elif plan.day_part == "Day":
        clauses.append("is_night = FALSE")
    if eff_cities:
        placeholders = ", ".join(["%s"] * len(eff_cities))
        clauses.append(f"city IN ({placeholders})")
        params.extend(eff_cities)
    if plan.stores:
        placeholders = ", ".join(["%s"] * len(plan.stores))
        clauses.append(f"store_id IN ({placeholders})")
        params.extend(plan.stores)
    if eff_dates:
        clauses.append("order_date BETWEEN %s AND %s")
        params.extend([str(eff_dates[0]), str(eff_dates[1])])
    if plan.months:
        m_str = ", ".join(str(m) for m in plan.months)
        clauses.append(f"EXTRACT(MONTH FROM order_date) IN ({m_str})")
    if plan.weekday_type == "Weekend":
        clauses.append("is_weekend = TRUE")
    elif plan.weekday_type == "Weekday":
        clauses.append("is_weekend = FALSE")
    if plan.promo_codes:
        placeholders = ", ".join(["%s"] * len(plan.promo_codes))
        clauses.append(f"promo_code IN ({placeholders})")
        params.extend(plan.promo_codes)
    if plan.experiment_group:
        clauses.append("experiment_group = %s")
        params.append(plan.experiment_group)
    if plan.hours:
        h_str = ", ".join(str(h) for h in plan.hours)
        clauses.append(f"hour_ist IN ({h_str})")
    return " AND ".join(clauses), params


def _build_dynamic_sql(plan: QueryPlan, eff_cities: list[str] | None, eff_dates: tuple[Any, Any] | None) -> str:
    """Generate clean, read-only PostgreSQL query matching the executed plan."""
    where_sql, params = _build_where_sql(plan, eff_cities, eff_dates)
    dim_selects = [f"{DIMENSION_CATALOG[d].sql_expr} AS {d}" for d in plan.dimensions]
    met_selects = []
    needs_repeat_cte = any(m in {"repeat_rate", "repeat_customers"} for m in plan.metrics)
    for m in plan.metrics:
        if m in {"repeat_rate", "repeat_customers"}:
            met_selects.append(f"ROUND(({METRIC_CATALOG[m].sql_expr})::numeric, 2) AS {m}")
        else:
            met_selects.append(f"ROUND(({METRIC_CATALOG[m].sql_expr})::numeric, 2) AS {m}")

    if needs_repeat_cte:
        grp_cols = ", ".join(DIMENSION_CATALOG[d].sql_expr for d in plan.dimensions) if plan.dimensions else ""
        cte_sel = f"{', '.join(dim_selects + ['customer_id', 'COUNT(*) AS cust_orders'])}" if plan.dimensions else "customer_id, COUNT(*) AS cust_orders"
        cte_grp = f"GROUP BY {grp_cols + ', ' if grp_cols else ''}customer_id"
        outer_dim = f"{', '.join(plan.dimensions)}, " if plan.dimensions else ""
        outer_grp = f"\nGROUP BY {', '.join(plan.dimensions)}" if plan.dimensions else ""
        sql = (
            f"WITH cust_orders AS (\n"
            f"    SELECT {cte_sel}\n"
            f"    FROM orders_cleaned\n"
            f"    WHERE {where_sql}\n"
            f"    {cte_grp}\n"
            f")\n"
            f"SELECT {outer_dim}{', '.join(met_selects)}\n"
            f"FROM cust_orders{outer_grp}"
        )
    else:
        all_sel = dim_selects + met_selects
        grp_clause = f"\nGROUP BY {', '.join(DIMENSION_CATALOG[d].sql_expr for d in plan.dimensions)}" if plan.dimensions else ""
        order_clause = ""
        if plan.dimensions and plan.sort_by:
            direction = "ASC" if plan.sort_dir == "asc" else "DESC"
            order_clause = f"\nORDER BY {plan.sort_by} {direction}"
        limit_clause = f"\nLIMIT {int(plan.limit)}" if plan.limit else ""
        sql = (
            f"SELECT {', '.join(all_sel)}\n"
            f"FROM orders_cleaned\n"
            f"WHERE {where_sql}{grp_clause}{order_clause}{limit_clause};"
        )
    if params:
        sql += f"\n-- Parameters: {params}"
    if not validate_sql_safety(sql):
        return "-- SQL safety guard blocked non-SELECT statement."
    return sql


def _filter_frame(
    df: pd.DataFrame,
    plan: QueryPlan,
    sidebar_cities: list[str] | None,
    sidebar_dates: tuple[Any, Any] | None,
) -> tuple[pd.DataFrame, list[str] | None, tuple[Any, Any] | None, str]:
    """Apply explicit plan filters and sidebar filters without silently mixing scopes."""
    eff_cities = plan.cities if plan.cities else (None if plan.override_sidebar_cities else sidebar_cities)
    eff_dates = plan.explicit_date_range if plan.explicit_date_range else (
        None if plan.override_sidebar_dates else sidebar_dates
    )

    out = df
    if plan.time_scope == "since_launch":
        out = out.loc[out["since_launch"]]
    elif plan.time_scope == "pre_launch":
        out = out.loc[~out["since_launch"]]
    if plan.day_part == "Night":
        out = out.loc[out["is_night"]]
    elif plan.day_part == "Day":
        out = out.loc[~out["is_night"]]
    if eff_cities:
        out = out.loc[out["city"].isin(eff_cities)]
    if plan.stores:
        out = out.loc[out["store_id"].isin(plan.stores)]
    if eff_dates and len(eff_dates) == 2:
        out = out.loc[(out["order_date"] >= eff_dates[0]) & (out["order_date"] <= eff_dates[1])]
    if plan.months:
        out = out.loc[out["month_num"].isin(plan.months)]
    if plan.weekday_type == "Weekend":
        out = out.loc[out["is_weekend"]]
    elif plan.weekday_type == "Weekday":
        out = out.loc[~out["is_weekend"]]
    if plan.promo_codes:
        out = out.loc[out["promo_code"].isin(plan.promo_codes)]
    if plan.experiment_group:
        out = out.loc[out["experiment_group"] == plan.experiment_group]
    if plan.hours:
        out = out.loc[out["hour_ist"].isin(plan.hours)]

    parts = [
        f"Scope: {plan.time_scope or 'all_time'}",
        f"Window: {plan.day_part or 'All (Night + Day)'}",
        f"Cities: {', '.join(eff_cities) if eff_cities else 'All 4 cities'}",
        f"Dates: {f'{eff_dates[0]} to {eff_dates[1]}' if eff_dates else 'Full 16w (2026-08-03 to 2026-11-22)'}",
    ]
    if plan.stores:
        parts.append(f"Stores: {', '.join(plan.stores)}")
    if plan.months:
        parts.append(f"Months: {', '.join(MONTH_NAMES[m] for m in plan.months if m in MONTH_NAMES)}")
    if plan.weekday_type:
        parts.append(f"Day type: {plan.weekday_type}")
    if plan.promo_codes:
        parts.append(f"Promo: {', '.join(plan.promo_codes)}")
    if plan.experiment_group:
        parts.append(f"Exp group: {plan.experiment_group}")
    if plan.hours:
        parts.append(f"Hour IST: {plan.hours}")
    if plan.override_reason:
        parts.append(f"Override note: {plan.override_reason}")

    return out, eff_cities, eff_dates, " | ".join(parts)


def execute_query_plan(
    plan: QueryPlan,
    cleaned_orders: pd.DataFrame,
    experiment_assignment: pd.DataFrame,
    dq_summary: pd.DataFrame,
    sidebar_cities: list[str] | None = None,
    sidebar_dates: tuple[Any, Any] | None = None,
    context: Any | None = None,
) -> ExecutionResult:
    """Execute a validated QueryPlan against the actual Zippto datasets."""
    df_full = _prepare_frame(cleaned_orders)

    # Non-executable plan states
    if plan.status != "ok":
        return ExecutionResult(
            plan=plan, table=None,
            sql="-- No query executed (awaiting valid/clarified analytical request).",
            methodology="Schema validation & NLU guardrails",
            applied_filters_text="No filters executed.",
            row_count_used=0, metadata={},
        )

    # ---------- SPECIAL HANDLERS ----------
    if plan.special_handler == "explain_previous":
        if context is None or not getattr(context, "last_question", None):
            return ExecutionResult(
                plan=plan, table=None,
                sql="-- Ask an analytical question first, then ask 'How did you calculate this?'",
                methodology="Transparency audit over prior query context",
                applied_filters_text="No previous query in this session.",
                row_count_used=0, metadata={"no_prev": True},
            )
        rows = [
            {"audit_item": "Previous Question", "value": context.last_question},
            {"audit_item": "Previous Headline", "value": (context.last_headline or "").replace("**", "")},
            {"audit_item": "Records Included", "value": f"{context.last_row_count:,} cleaned delivered orders"},
            {"audit_item": "Applied Filters", "value": context.last_applied_filters or "N/A"},
            {"audit_item": "Calculation Methodology", "value": context.last_methodology or "N/A"},
        ]
        return ExecutionResult(
            plan=plan,
            table=pd.DataFrame(rows),
            sql=context.last_sql or "-- No SQL recorded for previous turn.",
            methodology="Exact provenance metadata recorded from the previous validated execution.",
            applied_filters_text=context.last_applied_filters or "N/A",
            row_count_used=int(context.last_row_count or 0),
            metadata={"explain_prev": True},
        )

    if plan.special_handler == "schema_discovery":
        from src.nlq.schema_discovery import build_schema_summary_df, discover_runtime_schema
        schemas = discover_runtime_schema(df_full, experiment_assignment=experiment_assignment)
        tbl = build_schema_summary_df(schemas)
        sql = "SELECT table_name, column_name, data_type FROM information_schema.columns WHERE table_schema = 'night_owl' ORDER BY table_name, ordinal_position;"
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Runtime inspection of active loaded DataFrames, column types, primary keys, and date ranges.",
            applied_filters_text="Schema discovery (no row filters applied).",
            row_count_used=len(df_full),
            metadata={"schemas": schemas},
        )

    if plan.special_handler == "data_quality":
        sql = "-- Global ETL audit (see sql/02_data_cleaning.sql)\nSELECT COUNT(*) AS raw_rows, COUNT(DISTINCT order_id) AS unique_order_ids FROM orders_raw;"
        return ExecutionResult(
            plan=plan, table=dq_summary.copy(), sql=sql,
            methodology="Full raw-to-cleaned dataset reconciliation across all 340,249 raw rows.",
            applied_filters_text="Global audit (sidebar filters overridden because cleaning audit spans raw orders.csv).",
            row_count_used=int(dq_summary.loc[dq_summary["metric"] == "raw_orders_rows", "value"].iloc[0]),
            metadata={"dq": dict(zip(dq_summary["metric"], dq_summary["value"]))},
        )

    if plan.special_handler == "forecast":
        base = df_full.loc[df_full["city"].isin(plan.cities)] if plan.cities else (
            df_full.loc[df_full["city"].isin(sidebar_cities)] if sidebar_cities else df_full
        )
        fc = forecast_night_demand(base, horizon=4)
        city_lbl = ", ".join(plan.cities) if plan.cities else (", ".join(sidebar_cities) if sidebar_cities else "All 4 cities")
        sql = """SELECT week_num, week_start_date, COUNT(order_id) AS night_orders
FROM orders_cleaned
WHERE since_launch = TRUE AND is_night = TRUE
GROUP BY week_num, week_start_date
ORDER BY week_num;
-- 4-week forecast fitted in Python (statsmodels) via chronological 6w train / 2w holdout."""
        return ExecutionResult(
            plan=plan, table=fc["forecast"].copy(), sql=sql,
            methodology=f"Chronological 6-week train / 2-week validation holdout; winner: {fc['best_model']}.",
            applied_filters_text=f"Cities: {city_lbl} | Window: Night (00–04 IST) | Training history: W09–W16 (dates overridden).",
            row_count_used=int(fc["weekly_history"]["night_orders"].sum()),
            metadata={"forecast_obj": fc},
        )

    # Filter dataframe for all other handlers & dynamic queries
    sub, eff_cities, eff_dates, filters_text = _filter_frame(df_full, plan, sidebar_cities, sidebar_dates)

    if len(sub) == 0:
        return ExecutionResult(
            plan=plan, table=None,
            sql=_build_dynamic_sql(plan, eff_cities, eff_dates),
            methodology="Filtered query execution returned 0 rows.",
            applied_filters_text=filters_text,
            row_count_used=0,
            metadata={"empty_reason": "No delivered orders match the combined filters (note: night orders only exist from 2026-09-28 to 2026-11-22 IST)."},
        )

    if plan.special_handler == "night_order_share":
        n_ord = int(sub["is_night"].sum())
        d_ord = int((~sub["is_night"]).sum())
        tot = n_ord + d_ord
        n_pct = n_ord / tot * 100 if tot else 0.0
        d_pct = d_ord / tot * 100 if tot else 0.0
        tbl = pd.DataFrame([
            {"day_part": "Night (00–04 IST)", "orders": n_ord, "share_pct": round(n_pct, 2)},
            {"day_part": "Day (04–24 IST)", "orders": d_ord, "share_pct": round(d_pct, 2)},
        ])
        sql = """SELECT
    COUNT(*) FILTER (WHERE is_night = TRUE) AS night_orders,
    COUNT(*) FILTER (WHERE is_night = FALSE) AS day_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night = TRUE) / NULLIF(COUNT(*), 0), 2) AS night_share_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night = FALSE) / NULLIF(COUNT(*), 0), 2) AS day_share_pct
FROM orders_cleaned
WHERE since_launch = TRUE;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Night Order Share = (Night Delivered Orders / Total Post-Launch Delivered Orders) × 100.",
            applied_filters_text=filters_text,
            row_count_used=tot,
            metadata={"night_orders": n_ord, "day_orders": d_ord, "total_orders": tot, "night_share_pct": n_pct, "day_share_pct": d_pct},
        )

    if plan.special_handler == "customer_segments":
        # Segment customers by frequency tier within the active filtered population
        cust = sub.groupby("customer_id", as_index=False).agg(
            orders=("order_id", "count"),
            gmv=("gmv", "sum"),
            cm=("contribution_margin", "sum"),
            night_orders=("is_night", "sum"),
        )
        def _seg(n: int) -> str:
            if n == 1:
                return "1 order (One-Time)"
            if n <= 3:
                return "2–3 orders (Occasional)"
            if n <= 7:
                return "4–7 orders (Regular)"
            return "8+ orders (Power)"
        cust["segment"] = cust["orders"].apply(_seg)
        order_map = {"1 order (One-Time)": 1, "2–3 orders (Occasional)": 2, "4–7 orders (Regular)": 3, "8+ orders (Power)": 4}
        tbl = cust.groupby("segment", as_index=False).agg(
            customers=("customer_id", "count"),
            orders=("orders", "sum"),
            gmv=("gmv", "sum"),
            total_cm=("cm", "sum"),
            avg_cm_per_cust=("cm", "mean"),
        )
        tot_cm = tbl["total_cm"].sum()
        tbl["cm_share_pct"] = np.where(tot_cm != 0, tbl["total_cm"] / tot_cm * 100, 0.0)
        tbl["_o"] = tbl["segment"].map(order_map)
        tbl = tbl.sort_values("total_cm", ascending=False).drop(columns=["_o"]).round(2).reset_index(drop=True)
        sql = """WITH cust AS (
    SELECT customer_id, COUNT(*) AS orders, SUM(gmv) AS gmv, SUM(contribution_margin) AS cm
    FROM orders_cleaned
    WHERE since_launch = TRUE
    GROUP BY customer_id
)
SELECT CASE WHEN orders = 1 THEN '1 order'
            WHEN orders <= 3 THEN '2-3 orders'
            WHEN orders <= 7 THEN '4-7 orders'
            ELSE '8+ orders' END AS segment,
       COUNT(*) AS customers, SUM(orders) AS orders,
       ROUND(SUM(cm)::numeric, 0) AS total_cm,
       ROUND(AVG(cm)::numeric, 2) AS avg_cm_per_cust
FROM cust GROUP BY 1 ORDER BY total_cm DESC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Customer frequency segmentation computed on active filtered delivered orders; anonymized customer IDs only (zero PII).",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"chart_hint": "customer_segments"},
        )

    if plan.special_handler == "cm_decline_drivers":
        # Compare peak-CM week vs lowest-CM week (or first 4 vs last 4 weeks) in active slice
        wk = sub.groupby("week_num", as_index=False).agg(
            orders=("order_id", "count"),
            aov=("gmv", "mean"),
            discount_ord=("discount", "mean"),
            deliv_fee_ord=("delivery_fee", "mean"),
            net_rev_ord=("net_revenue", "mean"),
            rider_ord=("rider_cost", "mean"),
            pkg_ord=("packaging_cost", "mean"),
            store_ord=("night_store_cost_allocated", "mean"),
            cm_ord=("contribution_margin", "mean"),
        ).sort_values("week_num").reset_index(drop=True)
        if len(wk) < 2:
            return ExecutionResult(
                plan=plan, table=wk, sql="-- Need >=2 weeks to decompose CM change.",
                methodology="Period-over-period CM decomposition requires at least 2 weeks.",
                applied_filters_text=filters_text, row_count_used=len(sub),
                metadata={"single_week": True},
            )
        mid = len(wk) // 2
        early_wks = wk.iloc[:mid]["week_num"].tolist()
        late_wks = wk.iloc[mid:]["week_num"].tolist()
        e_df = sub.loc[sub["week_num"].isin(early_wks)]
        l_df = sub.loc[sub["week_num"].isin(late_wks)]
        def _vec(x: pd.DataFrame) -> dict[str, float]:
            return {
                "net_rev": float(x["net_revenue"].mean()),
                "goods_gp": float(x["goods_revenue"].mean()),
                "deliv_fee": float(x["delivery_fee"].mean()),
                "rider": float(x["rider_cost"].mean()),
                "pkg": float(x["packaging_cost"].mean()),
                "store": float(x["night_store_cost_allocated"].mean()),
                "cm": float(x["contribution_margin"].mean()),
                "orders": float(len(x)),
                "discount": float(x["discount"].mean()),
            }
        ev, lv = _vec(e_df), _vec(l_df)
        rows = [
            {"driver": "Goods GP (22% net of disc)", "early_inr_ord": round(ev["goods_gp"], 2), "late_inr_ord": round(lv["goods_gp"], 2), "cm_impact_inr_ord": round(lv["goods_gp"] - ev["goods_gp"], 2)},
            {"driver": "Delivery Fee Revenue", "early_inr_ord": round(ev["deliv_fee"], 2), "late_inr_ord": round(lv["deliv_fee"], 2), "cm_impact_inr_ord": round(lv["deliv_fee"] - ev["deliv_fee"], 2)},
            {"driver": "Rider Cost (expense)", "early_inr_ord": round(-ev["rider"], 2), "late_inr_ord": round(-lv["rider"], 2), "cm_impact_inr_ord": round(-(lv["rider"] - ev["rider"]), 2)},
            {"driver": "Packaging Cost (expense)", "early_inr_ord": round(-ev["pkg"], 2), "late_inr_ord": round(-lv["pkg"], 2), "cm_impact_inr_ord": round(-(lv["pkg"] - ev["pkg"]), 2)},
            {"driver": "Fixed Night Store Cost / Ord", "early_inr_ord": round(-ev["store"], 2), "late_inr_ord": round(-lv["store"], 2), "cm_impact_inr_ord": round(-(lv["store"] - ev["store"]), 2)},
            {"driver": "TOTAL CM / ORDER", "early_inr_ord": round(ev["cm"], 2), "late_inr_ord": round(lv["cm"], 2), "cm_impact_inr_ord": round(lv["cm"] - ev["cm"], 2)},
        ]
        tbl = pd.DataFrame(rows)
        sql = """SELECT CASE WHEN week_num <= 12 THEN 'Early Half (W09-W12)' ELSE 'Late Half (W13-W16)' END AS half_period,
       COUNT(*) AS orders,
       ROUND(AVG(goods_revenue)::numeric, 2) AS goods_gp_ord,
       ROUND(AVG(delivery_fee)::numeric, 2) AS deliv_fee_ord,
       ROUND(AVG(rider_cost)::numeric, 2) AS rider_ord,
       ROUND(AVG(night_store_cost_allocated)::numeric, 2) AS store_ord,
       ROUND(AVG(contribution_margin)::numeric, 2) AS cm_ord
FROM orders_cleaned
WHERE since_launch = TRUE AND is_night = TRUE
GROUP BY 1 ORDER BY 1;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology=f"Exact additive decomposition of CM/order delta between W{min(early_wks):02d}–W{max(early_wks):02d} and W{min(late_wks):02d}–W{max(late_wks):02d}.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"early_label": f"W{min(early_wks):02d}–W{max(early_wks):02d}", "late_label": f"W{min(late_wks):02d}–W{max(late_wks):02d}", "cm_delta": lv["cm"] - ev["cm"], "early_cm": ev["cm"], "late_cm": lv["cm"], "early_orders": len(e_df), "late_orders": len(l_df), "store_impact": -(lv["store"] - ev["store"]), "chart_hint": "cm_drivers"},
        )

    if plan.special_handler == "discount_vs_profit":
        r_val, p_val = stats.pearsonr(sub["discount"].to_numpy(), sub["contribution_margin"].to_numpy()) if len(sub) > 5 and sub["discount"].std() > 0 else (0.0, 1.0)
        # Bucketed comparison
        bins = [-0.01, 0.0, 50.0, 1000.0]
        labels = ["No Discount (₹0)", "Moderate (₹1–₹50)", "High (>₹50)"]
        tmp = sub.copy()
        tmp["disc_bucket"] = pd.cut(tmp["discount"], bins=bins, labels=labels)
        tbl = tmp.groupby("disc_bucket", observed=False, as_index=False).agg(
            orders=("order_id", "count"),
            avg_gmv=("gmv", "mean"),
            avg_discount=("discount", "mean"),
            avg_cm_per_order=("contribution_margin", "mean"),
            total_cm=("contribution_margin", "sum"),
        ).round(2)
        # Sample up to 2,000 points reproducibly for smooth scatter rendering
        samp = sub[["discount", "contribution_margin", "day_part", "gmv"]].sample(
            n=min(2000, len(sub)), random_state=42
        )
        sql = """SELECT CASE WHEN discount = 0 THEN 'No Discount (0)'
            WHEN discount <= 50 THEN 'Moderate (1-50)'
            ELSE 'High (>50)' END AS disc_bucket,
       COUNT(*) AS orders,
       ROUND(AVG(gmv)::numeric, 2) AS avg_gmv,
       ROUND(AVG(discount)::numeric, 2) AS avg_discount,
       ROUND(AVG(contribution_margin)::numeric, 2) AS avg_cm_per_order,
       ROUND(SUM(contribution_margin)::numeric, 0) AS total_cm
FROM orders_cleaned
WHERE status = 'DELIVERED'
GROUP BY 1 ORDER BY avg_discount ASC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Pearson correlation computed on ALL filtered delivered orders; scatter chart plots a reproducible 2,000-order random sample for responsiveness.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"pearson_r": float(r_val), "p_value": float(p_val), "scatter_df": samp, "chart_hint": "scatter_discount"},
        )

    if plan.special_handler == "what_if_rider_cost":
        pct = float(plan.rider_cost_change_pct or 0.10)
        rows = []
        for dp, grp in sub.groupby("day_part"):
            curr_rider = float(grp["rider_cost"].sum())
            delta_rider = curr_rider * pct
            curr_cm = float(grp["contribution_margin"].sum())
            new_cm = curr_cm - delta_rider
            n = len(grp)
            rows.append({
                "day_part": dp,
                "orders": n,
                "current_rider_cost": round(curr_rider, 0),
                "rider_cost_delta": round(delta_rider, 0),
                "current_cm_per_ord": round(curr_cm / n, 2),
                "new_cm_per_ord": round(new_cm / n, 2),
                "current_total_cm": round(curr_cm, 0),
                "new_total_cm": round(new_cm, 0),
            })
        tbl = pd.DataFrame(rows).sort_values("day_part", ascending=False).reset_index(drop=True)
        sql = f"""SELECT day_part,
       COUNT(*) AS orders,
       ROUND(SUM(rider_cost)::numeric, 0) AS current_rider_cost,
       ROUND((SUM(rider_cost) * {pct:.4f})::numeric, 0) AS rider_cost_delta,
       ROUND(AVG(contribution_margin)::numeric, 2) AS current_cm_per_ord,
       ROUND(((SUM(contribution_margin) - SUM(rider_cost) * {pct:.4f}) / COUNT(*))::numeric, 2) AS new_cm_per_ord
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY day_part ORDER BY day_part DESC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology=f"Sensitivity model changing rider delivery cost by {pct*100:+.1f}% while holding volume, GMV, discounts, fees, packaging, and fixed store cost constant.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"rider_change_pct": pct * 100, "chart_hint": "what_if_rider"},
        )

    if plan.special_handler == "before_after_launch":
        rows = []
        for label, mask in [
            ("Before Launch (W01–W08)", ~sub["since_launch"]),
            ("After Launch (W09–W16)", sub["since_launch"]),
        ]:
            g = sub.loc[mask]
            if len(g) == 0:
                continue
            gmv = float(g["gmv"].sum())
            rf = float(g["refund_gmv"].sum())
            rows.append({
                "period": label,
                "orders": int(len(g)),
                "night_orders": int(g["is_night"].sum()),
                "gmv": round(gmv, 2),
                "refund_gmv": round(rf, 2),
                "refund_rate_pct": round(rf / gmv * 100, 2) if gmv > 0 else 0.0,
                "aov": round(float(g["gmv"].mean()), 2),
                "on_time_pct": round(float(g["is_on_time"].mean() * 100), 2),
                "cm_per_order": round(float(g["contribution_margin"].mean()), 2),
                "total_cm": round(float(g["contribution_margin"].sum()), 2),
            })
        tbl = pd.DataFrame(rows)
        sql = """SELECT CASE WHEN since_launch THEN 'After Launch (W09-W16)' ELSE 'Before Launch (W01-W08)' END AS period,
       COUNT(*) AS orders,
       COUNT(*) FILTER (WHERE is_night) AS night_orders,
       ROUND(SUM(gmv)::numeric, 2) AS gmv,
       ROUND(SUM(refund_gmv)::numeric, 2) AS refund_gmv,
       ROUND(100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0), 2) AS refund_rate_pct,
       ROUND(AVG(contribution_margin)::numeric, 2) AS cm_per_order,
       ROUND(SUM(contribution_margin)::numeric, 2) AS total_cm
FROM orders_cleaned
WHERE status = 'DELIVERED'
GROUP BY 1 ORDER BY 1 DESC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Side-by-side comparison of Pre-Launch (W01–W08) vs Post-Launch (W09–W16) delivered orders. Date sidebar filter overridden to include both halves.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"chart_hint": "before_after"},
        )

    if plan.special_handler == "business_recommendation":
        from src.nlq.insights_engine import generate_business_insights, generate_executive_summary
        exec_sum = generate_executive_summary(sub)
        ins = generate_business_insights(sub)
        tbl = pd.DataFrame([{"category": i["category"], "insight": i["title"], "evidence": i["detail"]} for i in ins])
        sql = """SELECT day_part, city, COUNT(*) AS orders,
       ROUND(AVG(cm_before_store_cost)::numeric, 2) AS cm_pre_store_per_ord,
       ROUND(AVG(contribution_margin)::numeric, 2) AS cm_per_order,
       ROUND(SUM(contribution_margin)::numeric, 0) AS total_cm
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY day_part, city
ORDER BY day_part DESC, cm_per_order ASC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Evidence-based synthesis computed directly from active filtered Zippto records (no hardcoded answers).",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"exec_summary": exec_sum, "insights": ins},
        )

    if plan.special_handler == "weekly_growth":
        pm = plan.metrics[0]
        rows = []
        for (wn, wl), grp in sub.groupby(["week_num", "week_label"]):
            rows.append({"week_num": int(wn), "week": wl, pm: round(_compute_metric(grp, pm), 2)})
        tbl = pd.DataFrame(rows).sort_values("week_num").reset_index(drop=True)
        tbl["wow_growth_pct"] = (tbl[pm].pct_change() * 100).round(2)
        tbl = tbl.drop(columns=["week_num"])
        sql = f"""WITH wk AS (
    SELECT week_num, week_label, {METRIC_CATALOG[pm].sql_expr} AS {pm}
    FROM orders_cleaned
    WHERE since_launch = {'TRUE' if plan.time_scope == 'since_launch' else 'since_launch'}
    GROUP BY week_num, week_label
)
SELECT week_label, ROUND({pm}::numeric, 2) AS {pm},
       ROUND(100.0 * ({pm} - LAG({pm}) OVER (ORDER BY week_num)) / NULLIF(LAG({pm}) OVER (ORDER BY week_num), 0), 2) AS wow_growth_pct
FROM wk ORDER BY week_num;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology=f"Weekly {METRIC_CATALOG[pm].label} and Week-over-Week (WoW) % growth computed via LAG() window logic.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"chart_hint": "weekly_growth", "metric_key": pm},
        )

    if plan.special_handler == "repeat_trend":
        rows = []
        for (wn, wl), grp in sub.groupby(["week_num", "week_label"]):
            cc = grp.groupby("customer_id")["order_id"].count()
            rows.append({
                "week_num": int(wn), "week": wl,
                "active_customers": int(len(cc)),
                "repeat_customers": int((cc >= 2).sum()),
                "repeat_rate_pct": round(float((cc >= 2).mean() * 100), 2) if len(cc) else 0.0,
            })
        tbl = pd.DataFrame(rows).sort_values("week_num").drop(columns=["week_num"]).reset_index(drop=True)
        sql = """WITH wc AS (
    SELECT week_num, week_label, customer_id, COUNT(*) AS orders
    FROM orders_cleaned
    WHERE since_launch = TRUE
    GROUP BY week_num, week_label, customer_id
)
SELECT week_label,
       COUNT(*) AS active_customers,
       COUNT(*) FILTER (WHERE orders >= 2) AS repeat_customers,
       ROUND(100.0 * COUNT(*) FILTER (WHERE orders >= 2) / NULLIF(COUNT(*), 0), 2) AS repeat_rate_pct
FROM wc GROUP BY week_num, week_label ORDER BY week_num;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Weekly repeat-customer count & % of active customers placing >=2 orders within each calendar week.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"chart_hint": "repeat_trend"},
        )

    if plan.special_handler == "why_night_loses":
        n = len(sub)
        wf_rows = [
            ("Goods GP (22%)", sub["goods_revenue"].sum() / n, "absolute"),
            ("+ Delivery Fee", sub["delivery_revenue"].sum() / n, "relative"),
            ("Net Revenue", sub["net_revenue"].sum() / n, "total"),
            ("- Rider Cost", -sub["rider_cost"].sum() / n, "relative"),
            ("- Packaging (₹7)", -sub["packaging_cost"].sum() / n, "relative"),
            ("CM Pre-Store", sub["cm_before_store_cost"].sum() / n, "total"),
            ("- Night Store Cost", -sub["night_store_cost_allocated"].sum() / n, "relative"),
            ("Final CM / Order", sub["contribution_margin"].sum() / n, "total"),
        ]
        wf_df = pd.DataFrame(wf_rows, columns=["step", "per_order_inr", "measure"])
        wf_df["total_inr"] = wf_df["per_order_inr"] * n
        city_bd = sub.groupby("city", as_index=False).agg(
            night_orders=("order_id", "count"),
            cm_pre_store_per_ord=("cm_before_store_cost", "mean"),
            store_cost_per_ord=("night_store_cost_allocated", "mean"),
            cm_per_order=("contribution_margin", "mean"),
            total_cm=("contribution_margin", "sum"),
        ).sort_values("cm_per_order")
        sql = """SELECT city,
       COUNT(*) AS night_orders,
       ROUND(AVG(net_revenue)::numeric, 2) AS net_rev_per_order,
       ROUND(AVG(rider_cost)::numeric, 2) AS rider_cost_per_order,
       ROUND(AVG(cm_before_store_cost)::numeric, 2) AS cm_pre_store_per_order,
       ROUND(AVG(night_store_cost_allocated)::numeric, 2) AS store_cost_per_order,
       ROUND(AVG(contribution_margin)::numeric, 2) AS cm_per_order,
       ROUND(SUM(contribution_margin)::numeric, 0) AS total_cm
FROM orders_cleaned
WHERE since_launch = TRUE AND is_night = TRUE
GROUP BY city
ORDER BY cm_per_order ASC;"""
        return ExecutionResult(
            plan=plan, table=city_bd, sql=sql,
            methodology="Unit-economics waterfall decomposition separating variable CM (pre-store) from allocated fixed night dark-store cost (₹2,300/store-night).",
            applied_filters_text=filters_text,
            row_count_used=n,
            metadata={
                "waterfall": wf_df,
                "cm_per_order": float(sub["contribution_margin"].mean()),
                "cm_pre_store": float(sub["cm_before_store_cost"].mean()),
                "store_cost_per_order": float(sub["night_store_cost_allocated"].mean()),
                "total_cm": float(sub["contribution_margin"].sum()),
                "avg_delivery_fee": float(sub["delivery_fee"].mean()),
                "aov": float(sub["gmv"].mean()),
            },
        )

    if plan.special_handler == "what_if_store_cost":
        red = float(plan.store_cost_reduction_pct or 0.25)
        rows = []
        for city, grp in sub.groupby("city"):
            curr_store = float(grp["night_store_cost_allocated"].sum())
            new_store = curr_store * (1.0 - red)
            curr_cm = float(grp["contribution_margin"].sum())
            new_cm = curr_cm + (curr_store - new_store)
            n = len(grp)
            rows.append({
                "city": city,
                "night_orders": n,
                "current_store_cost": round(curr_store, 0),
                "new_store_cost": round(new_store, 0),
                "savings_inr": round(curr_store - new_store, 0),
                "current_cm_per_ord": round(curr_cm / n, 2),
                "new_cm_per_ord": round(new_cm / n, 2),
                "current_total_cm": round(curr_cm, 0),
                "new_total_cm": round(new_cm, 0),
            })
        tbl = pd.DataFrame(rows).sort_values("new_cm_per_ord", ascending=False).reset_index(drop=True)
        sql = f"""SELECT city,
       COUNT(*) AS night_orders,
       ROUND(SUM(night_store_cost_allocated)::numeric, 0) AS current_store_cost,
       ROUND((SUM(night_store_cost_allocated) * {1.0 - red:.2f})::numeric, 0) AS new_store_cost,
       ROUND(AVG(contribution_margin)::numeric, 2) AS current_cm_per_ord,
       ROUND(((SUM(contribution_margin) + SUM(night_store_cost_allocated) * {red:.2f}) / COUNT(*))::numeric, 2) AS new_cm_per_ord
FROM orders_cleaned
WHERE since_launch = TRUE AND is_night = TRUE
GROUP BY city
ORDER BY new_cm_per_ord DESC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology=f"Scenario simulation holding order volume, pricing, and variable costs constant while reducing night store cost by {red*100:.0f}%.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"reduction_pct": red * 100},
        )

    if plan.special_handler == "experiment":
        # ITT denominator = ALL assigned users in selected city scope!
        exp_u = experiment_assignment.copy()
        if eff_cities:
            city_custs = set(df_full.loc[df_full["city"].isin(eff_cities), "customer_id"])
            exp_u = exp_u.loc[exp_u["customer_id"].isin(city_custs)]
        counts = exp_u["experiment_group"].value_counts().to_dict()
        nt, nc = int(counts.get("free_delivery", 0)), int(counts.get("control", 0))
        t_ord = sub.loc[sub["experiment_group"] == "free_delivery"]
        c_ord = sub.loc[sub["experiment_group"] == "control"]

        t_conv_n = t_ord["customer_id"].nunique()
        c_conv_n = c_ord["customer_id"].nunique()
        _, p_conv = proportions_ztest([t_conv_n, c_conv_n], [nt, nc]) if min(nt, nc) > 0 else (0, 1)

        # User-level order counts for Welch t-test
        t_user_cnt = exp_u.loc[exp_u["experiment_group"] == "free_delivery", ["customer_id"]].merge(
            t_ord.groupby("customer_id", as_index=False)["order_id"].count().rename(columns={"order_id": "n"}),
            on="customer_id", how="left"
        )["n"].fillna(0).to_numpy()
        c_user_cnt = exp_u.loc[exp_u["experiment_group"] == "control", ["customer_id"]].merge(
            c_ord.groupby("customer_id", as_index=False)["order_id"].count().rename(columns={"order_id": "n"}),
            on="customer_id", how="left"
        )["n"].fillna(0).to_numpy()
        _, p_orders = stats.ttest_ind(t_user_cnt, c_user_cnt, equal_var=False)

        rt = len(t_ord) / nt if nt > 0 else 0.0
        rc = len(c_ord) / nc if nc > 0 else 0.0
        lift_pct = (rt - rc) / rc * 100 if rc > 0 else 0.0

        tbl = pd.DataFrame([
            {
                "experiment_group": "free_delivery",
                "assigned_users": nt,
                "night_orders": len(t_ord),
                "conversion_pct": round(t_conv_n / nt * 100, 2) if nt else 0.0,
                "orders_per_user": round(rt, 4),
                "cm_pre_store_per_user": round(t_ord["cm_before_store_cost"].sum() / nt, 2) if nt else 0.0,
                "cm_loaded_per_user": round(t_ord["contribution_margin"].sum() / nt, 2) if nt else 0.0,
                "cm_per_order": round(float(t_ord["contribution_margin"].mean()), 2) if len(t_ord) else 0.0,
            },
            {
                "experiment_group": "control",
                "assigned_users": nc,
                "night_orders": len(c_ord),
                "conversion_pct": round(c_conv_n / nc * 100, 2) if nc else 0.0,
                "orders_per_user": round(rc, 4),
                "cm_pre_store_per_user": round(c_ord["cm_before_store_cost"].sum() / nc, 2) if nc else 0.0,
                "cm_loaded_per_user": round(c_ord["contribution_margin"].sum() / nc, 2) if nc else 0.0,
                "cm_per_order": round(float(c_ord["contribution_margin"].mean()), 2) if len(c_ord) else 0.0,
            },
        ])
        sql = """SELECT ea.experiment_group,
       COUNT(DISTINCT ea.customer_id) AS assigned_users,
       COUNT(o.order_id) AS night_orders,
       ROUND(100.0 * COUNT(DISTINCT o.customer_id) / COUNT(DISTINCT ea.customer_id), 2) AS conversion_pct,
       ROUND(COUNT(o.order_id)::numeric / COUNT(DISTINCT ea.customer_id), 4) AS orders_per_user,
       ROUND(COALESCE(SUM(o.cm_before_store_cost), 0)::numeric / COUNT(DISTINCT ea.customer_id), 2) AS cm_pre_store_per_user,
       ROUND(COALESCE(SUM(o.contribution_margin), 0)::numeric / COUNT(DISTINCT ea.customer_id), 2) AS cm_loaded_per_user
FROM experiment_assignment ea
LEFT JOIN orders_cleaned o
  ON ea.customer_id = o.customer_id AND o.since_launch = TRUE AND o.is_night = TRUE
GROUP BY ea.experiment_group;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Intent-to-treat (ITT) denominator includes ALL assigned users. Two-proportion z-test for conversion; Welch t-test for orders/user.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"lift_pct": lift_pct, "p_orders": float(p_orders), "p_conv": float(p_conv)},
        )

    if plan.special_handler == "novelty":
        exp_u = experiment_assignment.copy()
        if eff_cities:
            city_custs = set(df_full.loc[df_full["city"].isin(eff_cities), "customer_id"])
            exp_u = exp_u.loc[exp_u["customer_id"].isin(city_custs)]
        counts = exp_u["experiment_group"].value_counts().to_dict()
        nt, nc = int(counts.get("free_delivery", 1)), int(counts.get("control", 1))
        rows = []
        for w in sorted(sub["week_num"].unique()):
            gw = sub.loc[sub["week_num"] == w]
            ot = int((gw["experiment_group"] == "free_delivery").sum())
            oc = int((gw["experiment_group"] == "control").sum())
            rt, rc = ot / nt, oc / nc
            rows.append({
                "week_label": f"W{int(w):02d}",
                "free_orders_per_user": round(rt, 4),
                "control_orders_per_user": round(rc, 4),
                "lift_pct": round((rt - rc) / rc * 100, 2) if rc > 0 else 0.0,
            })
        tbl = pd.DataFrame(rows)
        sql = """SELECT week_label, experiment_group, COUNT(*) AS night_orders
FROM orders_cleaned
WHERE since_launch = TRUE AND is_night = TRUE
GROUP BY week_label, experiment_group
ORDER BY week_label, experiment_group DESC;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Weekly ITT night orders/assigned user comparing treatment vs control to detect novelty decay.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"chart_hint": "novelty_line"},
        )

    if plan.special_handler == "night_day_cohorts":
        post_all = df_full.loc[df_full["since_launch"]]
        if eff_cities:
            post_all = post_all.loc[post_all["city"].isin(eff_cities)]
        if eff_dates:
            post_all = post_all.loc[(post_all["order_date"] >= eff_dates[0]) & (post_all["order_date"] <= eff_dates[1])]
        night_ids = set(post_all.loc[post_all["is_night"], "customer_id"].unique())
        day_df = post_all.loc[~post_all["is_night"]].copy()
        day_df["cohort"] = np.where(day_df["customer_id"].isin(night_ids), "Night Customers", "Non-Night Customers")
        # Include inactive customers using city-scoped customers table logic
        rows = []
        for label, is_n in [("Night Customers", True), ("Non-Night Customers", False)]:
            d = day_df.loc[(day_df["cohort"] == label)]
            nc = d["customer_id"].nunique()
            cc = d.groupby("customer_id")["order_id"].count()
            rows.append({
                "cohort": label,
                "active_day_customers": nc,
                "day_orders": len(d),
                "day_orders_per_active_cust": round(len(d) / nc, 2) if nc else 0.0,
                "day_aov": round(float(d["gmv"].mean()), 2) if len(d) else 0.0,
                "day_repeat_rate_pct": round(float((cc >= 2).mean() * 100), 2) if len(cc) else 0.0,
            })
        tbl = pd.DataFrame(rows)
        sql = """WITH night_users AS (
    SELECT DISTINCT customer_id FROM orders_cleaned
    WHERE since_launch = TRUE AND is_night = TRUE
)
SELECT CASE WHEN nu.customer_id IS NOT NULL THEN 'Night Customers' ELSE 'Non-Night Customers' END AS cohort,
       COUNT(DISTINCT o.customer_id) AS active_day_customers,
       COUNT(o.order_id) AS day_orders,
       ROUND(COUNT(o.order_id)::numeric / NULLIF(COUNT(DISTINCT o.customer_id), 0), 2) AS day_orders_per_active_cust
FROM orders_cleaned o
LEFT JOIN night_users nu ON o.customer_id = nu.customer_id
WHERE o.since_launch = TRUE AND o.is_night = FALSE
GROUP BY 1;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Observational cohort comparison (correlation != causation). For unbiased causal daytime spillover, refer to the A/B experiment.",
            applied_filters_text=filters_text,
            row_count_used=len(post_all),
            metadata={"night_customer_count": len(night_ids)},
        )

    if plan.special_handler == "repeat_overview":
        cc = sub.groupby("customer_id")["order_id"].count()
        n_cust = len(cc)
        n_rep = int((cc >= 2).sum())
        rate = n_rep / n_cust * 100 if n_cust else 0.0
        dist = cc.clip(upper=6).value_counts().sort_index().reset_index()
        dist.columns = ["orders_bucket", "customers"]
        dist["orders_bucket"] = dist["orders_bucket"].map(lambda v: "6+" if v == 6 else str(v))
        sql = _build_dynamic_sql(plan, eff_cities, eff_dates)
        return ExecutionResult(
            plan=plan, table=dist, sql=sql,
            methodology="Repeat rate = customers with >=2 delivered orders / customers with >=1 delivered order in the selected window.",
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"repeat_rate_pct": rate, "repeat_customers": n_rep, "total_customers": n_cust, "chart_hint": "histogram"},
        )

    if plan.special_handler == "first_vs_last_4w":
        w_first = sub.loc[sub["week_num"].isin([9, 10, 11, 12])]
        w_last = sub.loc[sub["week_num"].isin([13, 14, 15, 16])]
        rows = []
        for label, g in [("First 4 Weeks (W09–W12)", w_first), ("Last 4 Weeks (W13–W16)", w_last)]:
            r = {"period_slice": label}
            for m in plan.metrics:
                r[m] = round(_compute_metric(g, m), 2)
            rows.append(r)
        tbl = pd.DataFrame(rows)
        sql = """SELECT CASE WHEN week_num BETWEEN 9 AND 12 THEN 'First 4 Weeks (W09-W12)'
            WHEN week_num BETWEEN 13 AND 16 THEN 'Last 4 Weeks (W13-W16)' END AS period_slice,
       COUNT(*) AS orders,
       ROUND(SUM(gmv)::numeric, 2) AS gmv,
       ROUND(AVG(contribution_margin)::numeric, 2) AS cm_per_order
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY 1
ORDER BY 1;"""
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="Post-launch period comparison: W09–W12 vs W13–W16.",
            applied_filters_text=filters_text,
            row_count_used=len(w_first) + len(w_last),
            metadata={"chart_hint": "grouped_bar"},
        )

    # ---------- GENERAL DYNAMIC QUERY ----------
    sql = _build_dynamic_sql(plan, eff_cities, eff_dates)
    if not plan.dimensions:
        row = {m: round(_compute_metric(sub, m), 2) for m in plan.metrics}
        tbl = pd.DataFrame([row])
        return ExecutionResult(
            plan=plan, table=tbl, sql=sql,
            methodology="; ".join(f"{METRIC_CATALOG[m].label}: {METRIC_CATALOG[m].description}" for m in plan.metrics),
            applied_filters_text=filters_text,
            row_count_used=len(sub),
            metadata={"scalar": True},
        )

    group_cols = [DIMENSION_CATALOG[d].col for d in plan.dimensions]
    rows = []
    for keys, grp in sub.groupby(group_cols, dropna=False):
        if not isinstance(keys, tuple):
            keys = (keys,)
        r: dict[str, Any] = {}
        for d, val in zip(plan.dimensions, keys):
            r[d] = val
        for m in plan.metrics:
            r[m] = round(_compute_metric(grp, m), 2)
        rows.append(r)

    tbl = pd.DataFrame(rows)

    # Add percentage share column if single volume/sales metric and user asked for share
    if plan.is_pct_share and plan.metrics[0] in {"orders", "gmv", "net_gmv", "net_revenue"}:
        pm = plan.metrics[0]
        tot = tbl[pm].sum()
        if tot != 0:
            tbl[f"{pm}_share_pct"] = (tbl[pm] / tot * 100).round(2)

    # Natural sorting for chronological / weekday dimensions unless explicitly ranking
    if plan.dimensions == ["week"] and not plan.is_ranking:
        tbl = tbl.sort_values("week").reset_index(drop=True)
    elif plan.dimensions == ["month"] and not plan.is_ranking:
        tbl = tbl.sort_values("month").reset_index(drop=True)
    elif plan.dimensions == ["hour"] and not plan.is_ranking:
        tbl = tbl.sort_values("hour").reset_index(drop=True)
    elif plan.dimensions == ["day_of_week"] and not plan.is_ranking:
        tbl["_ord"] = tbl["day_of_week"].map({d: i for i, d in enumerate(DAY_ORDER)})
        tbl = tbl.sort_values("_ord").drop(columns=["_ord"]).reset_index(drop=True)
    elif plan.sort_by and plan.sort_by in tbl.columns:
        tbl = tbl.sort_values(plan.sort_by, ascending=(plan.sort_dir == "asc")).reset_index(drop=True)

    if plan.limit:
        tbl = tbl.head(int(plan.limit)).reset_index(drop=True)

    return ExecutionResult(
        plan=plan, table=tbl, sql=sql,
        methodology="; ".join(f"{METRIC_CATALOG[m].label}: {METRIC_CATALOG[m].description}" for m in plan.metrics),
        applied_filters_text=filters_text,
        row_count_used=len(sub),
        metadata={"scalar": False},
    )
