"""Bonus analytical modules: break-even sensitivity, rider/store efficiency, city experiment, pre/post day."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import PROCESSED_DIR, RAW_DIR
from src.data_loader import load_processed_data, load_raw_tables


def compute_bonus_tables(
    cleaned_orders: pd.DataFrame | None = None,
    raw_customers: pd.DataFrame | None = None,
    raw_exp: pd.DataFrame | None = None,
) -> dict[str, pd.DataFrame]:
    """Compute reproducible bonus analytical tables from actual datasets."""
    if cleaned_orders is None:
        cleaned_orders = load_processed_data()["cleaned_orders"]
    if raw_customers is None or raw_exp is None:
        raw = load_raw_tables(RAW_DIR)
        raw_customers = raw["customers"]
        raw_exp = raw["experiment_assignment"]

    post = cleaned_orders.loc[cleaned_orders["since_launch"]]
    pn = post.loc[post["is_night"]]

    # 1. Break-even sensitivity matrix (delivery fee x AOV at Rs 2,300/store-night)
    base_aov = float(pn["gmv"].mean())
    base_disc_pct = float(pn["discount"].sum() / pn["gmv"].sum())
    sens_rows = []
    for fee in [0, 15, 25, 35]:
        row = {"delivery_fee_inr": fee}
        for daov in [-50, 0, 50, 100]:
            aov = base_aov + daov
            cm_pre = (aov * (1.0 - base_disc_pct)) * 0.22 + fee - 58.0 - 7.0
            be = (2300.0 / cm_pre) if cm_pre > 0 else np.inf
            row[f"AOV_INR_{int(round(aov))}"] = round(be, 1)
        sens_rows.append(row)
    breakeven_df = pd.DataFrame(sens_rows)

    # 2. Rider & dark-store operational efficiency (night, post-launch)
    n_nights = max(int(pn["order_date"].nunique()), 1)
    r_rows = []
    for city, grp in pn.groupby("city"):
        n_rid = int(grp["rider_id"].nunique())
        n_st = int(grp["store_id"].nunique())
        r_rows.append({
            "city": city,
            "riders": n_rid,
            "night_stores": n_st,
            "night_orders": int(len(grp)),
            "orders_per_rider_night": round(len(grp) / (n_rid * n_nights), 2),
            "orders_per_store_night": round(len(grp) / (n_st * n_nights), 2),
            "on_time_pct": round(float(grp["is_on_time"].mean() * 100), 2),
            "avg_delivered_min": round(float(grp["delivered_minutes"].mean()), 2),
            "refund_rate_pct": round(float(grp["refund_gmv"].sum() / grp["gmv"].sum() * 100), 2),
        })
    efficiency_df = pd.DataFrame(r_rows).sort_values("orders_per_store_night", ascending=False).reset_index(drop=True)

    # 3. City-level experiment breakdown (ITT denominators per city)
    ce = raw_exp.merge(raw_customers[["customer_id", "city"]], on="customer_id", how="left")
    e_rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        nt = int(((ce["city"] == city) & (ce["experiment_group"] == "free_delivery")).sum())
        nc = int(((ce["city"] == city) & (ce["experiment_group"] == "control")).sum())
        c_pn = pn.loc[pn["city"] == city]
        ot = int((c_pn["experiment_group"] == "free_delivery").sum())
        oc = int((c_pn["experiment_group"] == "control").sum())
        rt, rc = ot / nt, oc / nc
        cmt_pre = float(c_pn.loc[c_pn["experiment_group"] == "free_delivery", "cm_before_store_cost"].sum() / nt)
        cmc_pre = float(c_pn.loc[c_pn["experiment_group"] == "control", "cm_before_store_cost"].sum() / nc)
        e_rows.append({
            "city": city,
            "n_free_delivery": nt,
            "n_control": nc,
            "free_orders_per_user": round(rt, 4),
            "control_orders_per_user": round(rc, 4),
            "lift_pct": round((rt - rc) / rc * 100, 2) if rc > 0 else 0.0,
            "free_pre_store_cm_per_user": round(cmt_pre, 2),
            "control_pre_store_cm_per_user": round(cmc_pre, 2),
            "pre_store_cm_diff_per_user": round(cmt_pre - cmc_pre, 2),
        })
    city_exp_df = pd.DataFrame(e_rows)

    # 4. Pre-launch vs Post-launch daytime comparison (cannibalization check)
    pre_d = cleaned_orders.loc[(~cleaned_orders["since_launch"]) & (~cleaned_orders["is_night"])]
    post_d = post.loc[~post["is_night"]]
    p_rows = []
    for label, s in [("Pre-Launch Day (W01–W08)", pre_d), ("Post-Launch Day (W09–W16)", post_d)]:
        gmv = float(s["gmv"].sum())
        rf = float(s["refund_gmv"].sum())
        p_rows.append({
            "period": label,
            "orders": int(len(s)),
            "gmv_inr": round(gmv, 2),
            "aov_inr": round(float(s["gmv"].mean()), 2),
            "cm_per_order_inr": round(float(s["contribution_margin"].mean()), 2),
            "on_time_pct": round(float(s["is_on_time"].mean() * 100), 2),
            "refund_rate_pct": round(rf / gmv * 100, 2) if gmv > 0 else 0.0,
        })
    pre_post_df = pd.DataFrame(p_rows)

    # Export reproducible CSVs
    breakeven_df.to_csv(PROCESSED_DIR / "bonus_breakeven_sensitivity.csv", index=False)
    efficiency_df.to_csv(PROCESSED_DIR / "bonus_rider_store_efficiency.csv", index=False)
    city_exp_df.to_csv(PROCESSED_DIR / "bonus_city_experiment.csv", index=False)
    pre_post_df.to_csv(PROCESSED_DIR / "bonus_pre_vs_post_day.csv", index=False)

    return {
        "breakeven_sensitivity": breakeven_df,
        "rider_store_efficiency": efficiency_df,
        "city_experiment": city_exp_df,
        "pre_vs_post_day": pre_post_df,
    }


if __name__ == "__main__":
    res = compute_bonus_tables()
    for k, df in res.items():
        print(f"\n=== {k} ===")
        print(df.to_string(index=False))
