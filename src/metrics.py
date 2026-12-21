"""Exact answers to all 12 Zippto Night Owl business questions."""
from __future__ import annotations

from typing import Any
import pandas as pd


def compute_12_business_answers(
    cleaned_orders: pd.DataFrame,
    dq_summary: pd.DataFrame,
    experiment_assignment: pd.DataFrame,
) -> dict[str, Any]:
    """Compute all 12 mandated business questions directly from cleaned analytical tables."""
    dq = dict(zip(dq_summary["metric"], dq_summary["value"]))
    post = cleaned_orders.loc[cleaned_orders["since_launch"]].copy()
    post_night = post.loc[post["is_night"]].copy()
    post_day = post.loc[~post["is_night"]].copy()

    # Q1: Total delivered orders after cleaning (all 16 weeks)
    q1_total_delivered = int(len(cleaned_orders))

    # Q2: Net GMV (GMV - refunds) by city since launch, ranked
    q2_city_net_gmv = (
        post.groupby("city", as_index=False)
        .agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            refunded_gmv=("refund_gmv", "sum"),
            net_gmv=("net_gmv", "sum"),
        )
        .sort_values("net_gmv", ascending=False)
        .reset_index(drop=True)
    )
    q2_city_net_gmv["rank"] = q2_city_net_gmv.index + 1

    # Q3: Night order share since launch (%)
    q3_night_share_pct = float(len(post_night) / len(post) * 100)

    # Q4: AOV (GMV) for night and day orders since launch
    q4_night_aov = float(post_night["gmv"].mean())
    q4_day_aov = float(post_day["gmv"].mean())

    # Q5: On-time % (delivered_minutes <= promised_minutes) since launch
    q5_night_on_time_pct = float(post_night["is_on_time"].mean() * 100)
    q5_day_on_time_pct = float(post_day["is_on_time"].mean() * 100)

    # Q6: Contribution margin per order since launch (incl. rider, packaging, night store cost)
    q6_night_cm_per_order = float(post_night["contribution_margin"].mean())
    q6_day_cm_per_order = float(post_day["contribution_margin"].mean())
    q6_night_cm_before_store = float(post_night["cm_before_store_cost"].mean())
    q6_night_total_cm = float(post_night["contribution_margin"].sum())
    q6_day_total_cm = float(post_day["contribution_margin"].sum())

    # Q7: City with most negative contribution margin per night order
    q7_city_night_cm = (
        post_night.groupby("city", as_index=False)
        .agg(
            night_orders=("order_id", "count"),
            total_cm=("contribution_margin", "sum"),
            cm_per_order=("contribution_margin", "mean"),
            cm_before_store_per_order=("cm_before_store_cost", "mean"),
            store_cost_per_order=("night_store_cost_allocated", "mean"),
        )
        .sort_values("cm_per_order", ascending=True)
        .reset_index(drop=True)
    )
    q7_worst_city = str(q7_city_night_cm.iloc[0]["city"])
    q7_worst_cm = float(q7_city_night_cm.iloc[0]["cm_per_order"])

    # Q8: Night repeat rate (of customers with >=1 night order since launch, % with >=2)
    cust_night_counts = post_night.groupby("customer_id")["order_id"].count()
    q8_night_customers = int(len(cust_night_counts))
    q8_repeat_customers = int((cust_night_counts >= 2).sum())
    q8_night_repeat_rate_pct = float(q8_repeat_customers / q8_night_customers * 100)

    # Q9: Refund rate (Refunded GMV / Original GMV * 100) since launch
    q9_night_refund_rate_pct = float(post_night["refund_gmv"].sum() / post_night["gmv"].sum() * 100)
    q9_day_refund_rate_pct = float(post_day["refund_gmv"].sum() / post_day["gmv"].sum() * 100)

    # Q10: Duplicate order rows removed
    q10_total_dups_removed = int(dq["total_duplicate_rows_removed"])
    q10_exact_dups = int(dq["exact_duplicates_raw"])
    q10_norm_only_dups = int(dq["normalized_only_duplicates_removed"])

    # Q11: Raw rows with timestamps stamped in UTC
    q11_utc_raw_rows = int(dq["utc_rows_in_raw"])

    # Q12: Experiment — night orders per assigned user (ITT denominator = ALL assigned users)
    assigned_counts = experiment_assignment["experiment_group"].value_counts().to_dict()
    n_treat = int(assigned_counts["free_delivery"])
    n_ctrl = int(assigned_counts["control"])
    orders_by_grp = post_night.groupby("experiment_group")["order_id"].count().to_dict()
    treat_orders = int(orders_by_grp.get("free_delivery", 0))
    ctrl_orders = int(orders_by_grp.get("control", 0))
    treat_rate = treat_orders / n_treat
    ctrl_rate = ctrl_orders / n_ctrl
    lift_pct = (treat_rate - ctrl_rate) / ctrl_rate * 100

    return {
        "Q1": {"delivered_orders_16w": q1_total_delivered},
        "Q2": {"city_net_gmv_ranked": q2_city_net_gmv},
        "Q3": {
            "night_orders": int(len(post_night)),
            "total_post_launch_orders": int(len(post)),
            "night_share_pct": q3_night_share_pct,
        },
        "Q4": {"night_aov": q4_night_aov, "day_aov": q4_day_aov},
        "Q5": {"night_on_time_pct": q5_night_on_time_pct, "day_on_time_pct": q5_day_on_time_pct},
        "Q6": {
            "night_cm_per_order": q6_night_cm_per_order,
            "day_cm_per_order": q6_day_cm_per_order,
            "night_cm_before_store_per_order": q6_night_cm_before_store,
            "night_total_cm": q6_night_total_cm,
            "day_total_cm": q6_day_total_cm,
        },
        "Q7": {
            "worst_city": q7_worst_city,
            "worst_city_cm_per_order": q7_worst_cm,
            "city_table": q7_city_night_cm,
        },
        "Q8": {
            "night_customers": q8_night_customers,
            "repeat_customers": q8_repeat_customers,
            "night_repeat_rate_pct": q8_night_repeat_rate_pct,
        },
        "Q9": {
            "night_refund_rate_pct": q9_night_refund_rate_pct,
            "day_refund_rate_pct": q9_day_refund_rate_pct,
            "night_refund_gmv": float(post_night["refund_gmv"].sum()),
            "day_refund_gmv": float(post_day["refund_gmv"].sum()),
        },
        "Q10": {
            "total_duplicate_rows_removed": q10_total_dups_removed,
            "exact_duplicates": q10_exact_dups,
            "normalized_only_duplicates": q10_norm_only_dups,
        },
        "Q11": {"utc_raw_rows": q11_utc_raw_rows},
        "Q12": {
            "n_free_delivery": n_treat,
            "n_control": n_ctrl,
            "free_delivery_night_orders": treat_orders,
            "control_night_orders": ctrl_orders,
            "free_delivery_rate": treat_rate,
            "control_rate": ctrl_rate,
            "abs_diff": treat_rate - ctrl_rate,
            "lift_pct": lift_pct,
        },
    }
