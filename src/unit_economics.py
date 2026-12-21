"""Financial modeling and unit economics calculations for Zippto Night Owl."""
from __future__ import annotations

import pandas as pd
import numpy as np


def summarize_unit_economics(
    orders: pd.DataFrame,
    group_cols: list[str] | None = None,
    ledger: pd.DataFrame | None = None,
    include_full_ledger_for_city: bool = False,
) -> pd.DataFrame:
    """Compute complete unit economics summary with exact financial reconciliation.

    Distinguishes:
      - cm_before_store_cost: Net Revenue - Rider Cost - Packaging Cost
      - contribution_margin:  CM before store cost - Allocated Night Store Cost
    """
    def _agg(df: pd.DataFrame) -> pd.Series:
        n = len(df)
        gmv = df["gmv"].sum()
        refund_gmv = df["refund_gmv"].sum()
        discount = df["discount"].sum()
        goods_rev = df["goods_revenue"].sum()
        deliv_rev = df["delivery_revenue"].sum()
        net_rev = df["net_revenue"].sum()
        rider = df["rider_cost"].sum()
        pkg = df["packaging_cost"].sum()
        store = df["night_store_cost_allocated"].sum()
        cm_pre = df["cm_before_store_cost"].sum()
        cm = df["contribution_margin"].sum()
        on_time = df["is_on_time"].mean() * 100 if n > 0 else np.nan
        return pd.Series({
            "orders": n,
            "gmv": gmv,
            "refund_gmv": refund_gmv,
            "net_gmv": gmv - refund_gmv,
            "refund_rate_pct": (refund_gmv / gmv * 100) if gmv > 0 else 0.0,
            "discount": discount,
            "goods_revenue": goods_rev,
            "delivery_revenue": deliv_rev,
            "net_revenue": net_rev,
            "rider_cost": rider,
            "packaging_cost": pkg,
            "night_store_cost": store,
            "cm_before_store_cost": cm_pre,
            "contribution_margin": cm,
            "aov": gmv / n if n > 0 else np.nan,
            "avg_discount": discount / n if n > 0 else np.nan,
            "net_rev_per_order": net_rev / n if n > 0 else np.nan,
            "rider_cost_per_order": rider / n if n > 0 else np.nan,
            "pkg_cost_per_order": pkg / n if n > 0 else np.nan,
            "store_cost_per_order": store / n if n > 0 else np.nan,
            "cm_before_store_per_order": cm_pre / n if n > 0 else np.nan,
            "cm_per_order": cm / n if n > 0 else np.nan,
            "cm_pct_of_gmv": (cm / gmv * 100) if gmv > 0 else np.nan,
            "cm_pct_of_net_rev": (cm / net_rev * 100) if net_rev > 0 else np.nan,
            "on_time_pct": on_time,
        })

    if not group_cols:
        res = _agg(orders).to_frame().T
    else:
        res = orders.groupby(group_cols, as_index=False, dropna=False).apply(
            _agg, include_groups=False
        ).reset_index(drop=True)

    # Optionally ensure fixed night store cost reflects full ledger (even if zero-order nights exist)
    if include_full_ledger_for_city and ledger is not None and group_cols == ["city"]:
        l_city = ledger.groupby("city", as_index=False)["night_store_cost"].sum().rename(
            columns={"night_store_cost": "ledger_store_cost"}
        )
        res = res.merge(l_city, on="city", how="left")
        res["ledger_store_cost"] = res["ledger_store_cost"].fillna(0.0)
        res["store_cost_reconciliation_diff"] = res["night_store_cost"] - res["ledger_store_cost"]

    return res


def build_revenue_waterfall(orders_subset: pd.DataFrame) -> pd.DataFrame:
    """Build step-by-step financial waterfall table from GMV to Contribution Margin."""
    gmv = float(orders_subset["gmv"].sum())
    discount = float(orders_subset["discount"].sum())
    goods_after_disc = gmv - discount
    cogs = goods_after_disc * (1.0 - 0.22)  # implied COGS (78% of discounted GMV)
    goods_rev = float(orders_subset["goods_revenue"].sum())
    deliv_rev = float(orders_subset["delivery_revenue"].sum())
    net_rev = float(orders_subset["net_revenue"].sum())
    rider = float(orders_subset["rider_cost"].sum())
    pkg = float(orders_subset["packaging_cost"].sum())
    store = float(orders_subset["night_store_cost_allocated"].sum())
    cm = float(orders_subset["contribution_margin"].sum())
    n = len(orders_subset)

    rows = [
        ("Gross GMV", gmv, "absolute"),
        ("Less: Discounts", -discount, "relative"),
        ("Less: COGS (78% of Net Goods)", -cogs, "relative"),
        ("Goods Gross Profit (22%)", goods_rev, "total"),
        ("Plus: Delivery Fee Revenue", deliv_rev, "relative"),
        ("Net Revenue", net_rev, "total"),
        ("Less: Rider Cost", -rider, "relative"),
        ("Less: Packaging Cost (₹7/order)", -pkg, "relative"),
        ("Less: Night Store Cost (₹2,300/night)", -store, "relative"),
        ("Contribution Margin", cm, "total"),
    ]
    df = pd.DataFrame(rows, columns=["step", "amount_inr", "measure"])
    df["per_order_inr"] = df["amount_inr"] / n if n > 0 else 0.0
    df["pct_of_gmv"] = df["amount_inr"] / gmv * 100 if gmv > 0 else 0.0
    return df


def compute_all_unit_economics_tables(
    cleaned_orders: pd.DataFrame, ledger: pd.DataFrame
) -> dict[str, pd.DataFrame]:
    """Generate complete suite of financial profitability tables."""
    post = cleaned_orders.loc[cleaned_orders["since_launch"]].copy()
    post_night = post.loc[post["is_night"]].copy()
    post_day = post.loc[~post["is_night"]].copy()

    overall_post = summarize_unit_economics(post, group_cols=["day_part"])
    overall_all_time = summarize_unit_economics(cleaned_orders, group_cols=["period", "day_part"])
    city_day_part = summarize_unit_economics(post, group_cols=["city", "day_part"])
    city_night = summarize_unit_economics(
        post_night, group_cols=["city"], ledger=ledger, include_full_ledger_for_city=True
    ).sort_values("cm_per_order")
    hourly_post = summarize_unit_economics(post, group_cols=["hour_ist"]).sort_values("hour_ist")
    city_hourly_night = summarize_unit_economics(
        post_night, group_cols=["city", "hour_ist"]
    ).sort_values(["city", "hour_ist"])
    store_night = summarize_unit_economics(
        post_night, group_cols=["store_id", "city"]
    ).sort_values("cm_per_order")
    weekly_post = summarize_unit_economics(
        post, group_cols=["week_num", "week_label", "day_part"]
    ).sort_values(["week_num", "day_part"])
    weekly_all = summarize_unit_economics(
        cleaned_orders, group_cols=["week_num", "week_label", "day_part"]
    ).sort_values(["week_num", "day_part"])
    exp_night = summarize_unit_economics(
        post_night, group_cols=["experiment_group"]
    )
    waterfall_night = build_revenue_waterfall(post_night)
    waterfall_day = build_revenue_waterfall(post_day)

    # Check exact reconciliation: sum of city night == overall night
    night_cm_diff = abs(
        city_night["contribution_margin"].sum() - post_night["contribution_margin"].sum()
    )
    store_cost_diff = abs(
        post_night["night_store_cost_allocated"].sum() - ledger["night_store_cost"].sum()
    )
    assert night_cm_diff < 1e-4, f"City night CM mismatch: {night_cm_diff}"
    assert store_cost_diff < 1e-4, f"Store night cost mismatch: {store_cost_diff}"

    return {
        "overall_post": overall_post,
        "overall_all_time": overall_all_time,
        "city_day_part": city_day_part,
        "city_night": city_night,
        "hourly_post": hourly_post,
        "city_hourly_night": city_hourly_night,
        "store_night": store_night,
        "weekly_post": weekly_post,
        "weekly_all": weekly_all,
        "exp_night": exp_night,
        "waterfall_night": waterfall_night,
        "waterfall_day": waterfall_day,
    }
