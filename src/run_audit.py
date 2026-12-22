"""Comprehensive independent audit script for Zippto Night Owl Evaluation."""
from __future__ import annotations

import json
import numpy as np
import pandas as pd

from src.ask_the_data import ask_assistant
from src.config import PROCESSED_DIR
from src.data_loader import load_processed_data, load_raw_tables


def main() -> None:
    d = load_processed_data()
    r = load_raw_tables()
    co = d["cleaned_orders"]
    exp = r["experiment_assignment"]
    dq = d["data_quality_summary"]
    km = json.load(open(PROCESSED_DIR / "key_metrics.json", encoding="utf-8"))

    print("=== 1. ASK THE DATA: NIGHT VS DAY COMPARATIVE QUESTIONS ===")
    for q in [
        "Compare night and day refund rate.",
        "What is the refund rate for night vs day?",
        "What is the night refund rate?",
        "Compare Night and Day on-time delivery.",
        "Compare night and day AOV.",
        "Compare night and day profitability.",
        "What is the difference between night and day refund rate?",
    ]:
        res = ask_assistant(q, co, exp, dq)
        print(f"\nQ: {q}")
        print(f"  status={res.status} | intent={res.intent} | metrics={res.plan.metrics} | dims={res.plan.dimensions} | day_part={res.plan.day_part} | scope={res.plan.time_scope}")
        print(f"  headline: {res.headline}")
        if res.table is not None:
            print(res.table.to_string(index=False))

    print("\n=== 2. INDEPENDENT FROM-SCRATCH REFUND RATE CHECK ===")
    post = co.loc[co["since_launch"]]
    for dp in ["Night", "Day"]:
        s = post.loc[post["day_part"] == dp]
        rf = float(s["refund_gmv"].sum())
        gv = float(s["gmv"].sum())
        rr_gmv = rf / gv * 100
        rr_cnt = float(s["has_refund"].mean() * 100)
        print(f"  {dp:5s}: refund_gmv/gmv = {rr_gmv:.4f}% ({rf:,.2f} / {gv:,.2f}) | count_rate = {rr_cnt:.4f}%")

    print("\n=== 3. EXPERIMENT CONTAMINATION & INTEGRITY CHECK ===")
    pn = post.loc[post["is_night"]]
    print("  control orders w/ delivery_fee != 25 at night:", int((pn.loc[pn["experiment_group"] == "control", "delivery_fee"] != 25).sum()))
    print("  free_delivery orders w/ delivery_fee != 0 at night:", int((pn.loc[pn["experiment_group"] == "free_delivery", "delivery_fee"] != 0).sum()))
    print("  night orders w/ missing experiment_group:", int(pn["experiment_group"].isna().sum()))
    print("  users w/ >1 experiment_group in cleaned_orders:", int(co.groupby("customer_id")["experiment_group"].nunique().gt(1).sum()))
    print("  assigned users w/ 0 delivered orders:", int((~exp["customer_id"].isin(co["customer_id"])).sum()))
    print("  assigned users w/ 0 orders (even cancelled):", int((~exp["customer_id"].isin(r["orders"]["customer_id"])).sum()))
    print("  pre-launch orders w/ delivery_fee == 0:", int((co.loc[~co["since_launch"], "delivery_fee"] == 0).sum()))
    print("  post-launch daytime delivery_fee counts:", post.loc[~post["is_night"], "delivery_fee"].value_counts().to_dict())

    # City-level experiment breakdown
    ce = exp.merge(r["customers"][["customer_id", "city"]], on="customer_id", how="left")
    print("\n=== 4. CITY-LEVEL EXPERIMENT BREAKDOWN ===")
    rows = []
    for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        nt = int(((ce["city"] == city) & (ce["experiment_group"] == "free_delivery")).sum())
        nc = int(((ce["city"] == city) & (ce["experiment_group"] == "control")).sum())
        c_pn = pn.loc[pn["city"] == city]
        ot = int((c_pn["experiment_group"] == "free_delivery").sum())
        oc = int((c_pn["experiment_group"] == "control").sum())
        rt, rc = ot / nt, oc / nc
        cmt_pre = float(c_pn.loc[c_pn["experiment_group"] == "free_delivery", "cm_before_store_cost"].sum() / nt)
        cmc_pre = float(c_pn.loc[c_pn["experiment_group"] == "control", "cm_before_store_cost"].sum() / nc)
        rows.append({
            "city": city, "n_free": nt, "n_ctrl": nc,
            "free_ord_per_u": round(rt, 4), "ctrl_ord_per_u": round(rc, 4),
            "lift_pct": round((rt - rc) / rc * 100, 2),
            "free_pre_cm_per_u": round(cmt_pre, 2), "ctrl_pre_cm_per_u": round(cmc_pre, 2),
        })
    print(pd.DataFrame(rows).to_string(index=False))

    print("\n=== 5. PRE-LAUNCH VS POST-LAUNCH DAYTIME COMPARISON ===")
    pre_d = co.loc[(~co["since_launch"]) & (~co["is_night"])]
    post_d = co.loc[(co["since_launch"]) & (~co["is_night"])]
    for lbl, s in [("Pre-Launch Day (W1-W8)", pre_d), ("Post-Launch Day (W9-W16)", post_d)]:
        gmv = float(s["gmv"].sum())
        rf = float(s["refund_gmv"].sum())
        print(
            f"  {lbl}: orders={len(s):,}, gmv={gmv:,.0f}, aov={s['gmv'].mean():.2f}, "
            f"cm/ord={s['contribution_margin'].mean():.2f}, on_time={s['is_on_time'].mean()*100:.2f}%, "
            f"refund_rate={rf/gmv*100:.2f}%"
        )

    print("\n=== 6. RIDER & STORE OPERATIONAL EFFICIENCY (NIGHT) ===")
    r_rows = []
    for city, grp in pn.groupby("city"):
        n_rid = grp["rider_id"].nunique()
        n_st = grp["store_id"].nunique()
        r_rows.append({
            "city": city, "riders": n_rid, "night_stores": n_st,
            "night_orders": len(grp),
            "orders_per_rider_night": round(len(grp) / (n_rid * 56), 2),
            "orders_per_store_night": round(len(grp) / (n_st * 56), 2),
            "on_time_pct": round(grp["is_on_time"].mean() * 100, 2),
            "avg_deliv_min": round(grp["delivered_minutes"].mean(), 2),
            "refund_rate_pct": round(grp["refund_gmv"].sum() / grp["gmv"].sum() * 100, 2),
        })
    print(pd.DataFrame(r_rows).sort_values("orders_per_store_night", ascending=False).to_string(index=False))

    print("\n=== 7. BREAK-EVEN SENSITIVITY (ORDERS/STORE-NIGHT NEEDED AT Rs 2,300/NIGHT) ===")
    # Vary delivery fee (0, 15, 25, 35) x AOV delta (-50, 0, +50, +100) using actual avg discount & packaging & rider cost
    base_aov = float(pn["gmv"].mean())
    base_disc_pct = float(pn["discount"].sum() / pn["gmv"].sum())
    sens_rows = []
    for fee in [0, 15, 25, 35]:
        row = {"delivery_fee_inr": fee}
        for daov in [-50, 0, 50, 100]:
            aov = base_aov + daov
            cm_pre = (aov * (1 - base_disc_pct)) * 0.22 + fee - 58.0 - 7.0
            be = 2300.0 / cm_pre if cm_pre > 0 else np.inf
            row[f"AOV_{int(round(aov))}"] = round(be, 1)
        sens_rows.append(row)
    print(pd.DataFrame(sens_rows).to_string(index=False))

    print("\n=== 8. KEY METRICS CHECK AGAINST RECOMPUTED ===")
    print("  Q1:", km["Q1"]["delivered_orders_16w"], "vs", len(co))
    print("  Q3:", round(km["Q3"]["night_share_pct"], 4), "vs", round(len(pn) / len(post) * 100, 4))
    print("  Q9 night:", round(km["Q9"]["night_refund_rate_pct"], 4), "vs", round(pn["refund_gmv"].sum() / pn["gmv"].sum() * 100, 4))
    print("  Q9 day  :", round(km["Q9"]["day_refund_rate_pct"], 4), "vs", round(post_d["refund_gmv"].sum() / post_d["gmv"].sum() * 100, 4))

    print("\n=== 9. CHECK CITY COLUMN MATCH IN customers vs cleaned_orders ===")
    print("  customers missing from cleaned_orders (no delivered ord):", int((~r["customers"]["customer_id"].isin(co["customer_id"])).sum()))


if __name__ == "__main__":
    main()
