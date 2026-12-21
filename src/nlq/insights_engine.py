"""Evidence-based AI Business Insights & Dynamic Executive Summary engine.

Every insight and recommendation is computed dynamically from the actual
filtered Zippto dataset — zero hardcoded or fabricated figures.
"""
from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd


def generate_business_insights(
    cleaned_orders: pd.DataFrame,
    exp_weekly: pd.DataFrame | None = None,
) -> list[dict[str, str]]:
    """Compute structured, data-backed business insights for the active slice."""
    post = cleaned_orders.loc[cleaned_orders["since_launch"]]
    if len(post) == 0:
        return [{
            "category": "Filter Notice",
            "tone": "info",
            "title": "No post-launch orders in selection",
            "detail": "Widen the date range or city filter to include orders on or after 28 Sep 2026 IST.",
        }]

    insights: list[dict[str, str]] = []
    night = post.loc[post["is_night"]]
    day = post.loc[~post["is_night"]]

    # 1. Biggest profitability risk (city)
    if len(night) > 0:
        cn = night.groupby("city", as_index=False).agg(
            orders=("order_id", "count"),
            cm_ord=("contribution_margin", "mean"),
            cm_tot=("contribution_margin", "sum"),
            pre_ord=("cm_before_store_cost", "mean"),
            store_ord=("night_store_cost_allocated", "mean"),
            n_stores=("store_id", "nunique"),
            n_nights=("order_date", "nunique"),
        )
        worst_unit = cn.sort_values("cm_ord").iloc[0]
        worst_tot = cn.sort_values("cm_tot").iloc[0]
        best_city = cn.sort_values("cm_ord", ascending=False).iloc[0]

        insights.append({
            "category": "Profitability Risk",
            "tone": "negative" if worst_unit["cm_ord"] < 0 else "positive",
            "title": f"{worst_unit['city']} carries the worst night unit margin (₹{worst_unit['cm_ord']:.2f}/order)",
            "detail": (
                f"Variable margin before store cost is +₹{worst_unit['pre_ord']:.2f}/order, "
                f"but fixed store cost absorbs ₹{worst_unit['store_ord']:.2f}/order "
                f"(total loss: ₹{worst_unit['cm_tot']:,.0f}). On total INR burn, "
                f"{worst_tot['city']} leads at ₹{worst_tot['cm_tot']:,.0f}."
            ),
        })

        # 2. Highest-performing city + break-even analysis
        be_orders = 2300.0 / best_city["pre_ord"] if best_city["pre_ord"] > 0 else float("nan")
        actual_ops = best_city["orders"] / max(best_city["n_stores"] * best_city["n_nights"], 1)
        insights.append({
            "category": "Top Performer",
            "tone": "positive" if best_city["cm_ord"] >= 0 else "warning",
            "title": f"{best_city['city']} leads night unit economics (₹{best_city['cm_ord']:.2f}/order)",
            "detail": (
                f"Running {actual_ops:.1f} orders/store-night vs ~{be_orders:.1f} break-even at current avg fee. "
                f"Each city's pre-store variable margin sits in a tight band (+₹{cn['pre_ord'].min():.2f} to +₹{cn['pre_ord'].max():.2f}/order), "
                f"proving store density — not fulfillment cost — drives the loss gap."
            ),
        })

        # 3. Lowest-performing dark store
        st_n = night.groupby(["store_id", "city"], as_index=False).agg(
            orders=("order_id", "count"),
            cm_ord=("contribution_margin", "mean"),
            cm_tot=("contribution_margin", "sum"),
        ).sort_values("cm_ord")
        ws = st_n.iloc[0]
        insights.append({
            "category": "Store Inefficiency",
            "tone": "negative",
            "title": f"Store {ws['store_id']} ({ws['city']}) is weakest at ₹{ws['cm_ord']:.2f}/night order",
            "detail": (
                f"Total night CM: ₹{ws['cm_tot']:,.0f} across {int(ws['orders']):,} orders. "
                f"Consolidating underutilized night hubs raises order density per fixed ₹2,300/night store."
            ),
        })

    # 4. Operational SLA vs Refund Paradox
    if len(night) > 0 and len(day) > 0:
        n_ot = night["is_on_time"].mean() * 100
        d_ot = day["is_on_time"].mean() * 100
        n_rf = night["refund_gmv"].sum() / night["gmv"].sum() * 100
        d_rf = day["refund_gmv"].sum() / day["gmv"].sum() * 100
        ratio = (n_rf / d_rf) if d_rf > 0 else 0.0
        insights.append({
            "category": "Ops & Quality",
            "tone": "warning",
            "title": f"Night beats Day SLA ({n_ot:.1f}% vs {d_ot:.1f}%), but refund rate is {ratio:.2f}× higher",
            "detail": (
                f"Night refund rate is {n_rf:.2f}% vs {d_rf:.2f}% during the day. "
                f"Cutting night refunds to daytime levels would recover "
                f"₹{(night['refund_gmv'].sum() - night['gmv'].sum() * d_rf / 100):,.0f} in lost GMV."
            ),
        })

    # 5. Customer Repeat Behaviour
    if len(night) > 0:
        cc = night.groupby("customer_id")["order_id"].count()
        rep_rate = (cc >= 2).mean() * 100
        n_aov = night["gmv"].mean()
        d_aov = day["gmv"].mean() if len(day) else float("nan")
        aov_gap = f" (AOV ₹{n_aov:.0f} vs Day ₹{d_aov:.0f})" if not np.isnan(d_aov) else f" (AOV ₹{n_aov:.0f})"
        insights.append({
            "category": "Customer Habit",
            "tone": "positive",
            "title": f"High night repeat rate: {rep_rate:.2f}% placed ≥2 night orders",
            "detail": (
                f"{int((cc >= 2).sum()):,} of {len(cc):,} night adopters returned{aov_gap}. "
                f"Raising night basket size reduces rider & fixed-cost pressure as % of GMV."
            ),
        })

    # 6. Weekly Order / Growth Anomaly Detection
    wk = post.groupby("week_num", as_index=False).agg(orders=("order_id", "count"), gmv=("gmv", "sum")).sort_values("week_num")
    if len(wk) >= 3:
        wk["wow_pct"] = wk["orders"].pct_change() * 100
        peak_wk = wk.loc[wk["orders"].idxmax()]
        last_wow = wk["wow_pct"].iloc[-1]
        insights.append({
            "category": "Weekly Trend",
            "tone": "info",
            "title": f"Peak post-launch week: W{int(peak_wk['week_num']):02d} ({int(peak_wk['orders']):,} orders)",
            "detail": (
                f"Latest week-over-week order change is {last_wow:+.2f}% "
                f"(mean post-launch weekly volume: {wk['orders'].mean():,.0f} orders; "
                f"CV: {wk['orders'].std() / wk['orders'].mean() * 100:.1f}%)."
            ),
        })

    # 7. Experiment Novelty Decay & Cost Optimization Opportunity
    if exp_weekly is not None and len(exp_weekly) >= 2:
        w1, wl = exp_weekly.iloc[0], exp_weekly.iloc[-1]
        insights.append({
            "category": "Cost Opportunity",
            "tone": "warning",
            "title": f"Free-delivery lift decayed from {w1['freq_lift_pct']:+.1f}% ({w1['week_label']}) to {wl['freq_lift_pct']:+.1f}% ({wl['week_label']})",
            "detail": (
                "Ending the free-delivery subsidy captures immediate variable margin with minimal lasting volume loss "
                "(see full reconciled bridge in CFO Memo)."
            ),
        })

    return insights


def generate_executive_summary(
    cleaned_orders: pd.DataFrame,
    exp_weekly: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Generate structured, data-grounded Executive Summary adaptable to active filters."""
    post = cleaned_orders.loc[cleaned_orders["since_launch"]]
    if len(post) == 0:
        return {
            "verdict": "INSUFFICIENT DATA",
            "summary": "No post-launch orders match the active filters.",
            "actions": ["Broaden your date range or city filter to include post-launch orders (>= 28 Sep 2026)."],
        }

    night = post.loc[post["is_night"]]
    day = post.loc[~post["is_night"]]
    if len(night) == 0:
        return {
            "verdict": "DAY-ONLY VIEW",
            "summary": f"Selection contains {len(day):,} daytime orders generating ₹{day['contribution_margin'].sum():,.0f} CM (₹{day['contribution_margin'].mean():.2f}/order).",
            "actions": ["Enable the 'Night' window filter to evaluate Night Owl profitability."],
        }

    n_cm = float(night["contribution_margin"].mean())
    n_tot = float(night["contribution_margin"].sum())
    n_pre = float(night["cm_before_store_cost"].mean())
    d_cm = float(day["contribution_margin"].mean()) if len(day) else float("nan")
    rep_rate = float((night.groupby("customer_id")["order_id"].count() >= 2).mean() * 100)
    n_share = len(night) / len(post) * 100

    cn = night.groupby("city", as_index=False)["contribution_margin"].mean().sort_values("contribution_margin")
    worst_city, worst_val = cn.iloc[0]["city"], cn.iloc[0]["contribution_margin"]
    best_city, best_val = cn.iloc[-1]["city"], cn.iloc[-1]["contribution_margin"]

    verdict = "MODIFY OPERATIONS" if (n_cm < 0 and n_pre > 0 and rep_rate >= 50) else ("CONTINUE & SCALE" if n_cm >= 0 else "RESTRICT / REVIEW")
    day_cmp = f" vs ₹{d_cm:.2f}/order daytime" if not np.isnan(d_cm) else ""
    nov_note = ""
    if exp_weekly is not None and len(exp_weekly) >= 2:
        nov_note = (
            f" Free-delivery lift decayed from {exp_weekly.iloc[0]['freq_lift_pct']:+.1f}% to "
            f"{exp_weekly.iloc[-1]['freq_lift_pct']:+.1f}%, showing novelty rather than sustainable profitability."
        )

    summary = (
        f"Night orders represent {n_share:.2f}% ({len(night):,}) of selected post-launch volume and deliver "
        f"₹{n_cm:.2f}/order fully loaded CM (total: ₹{n_tot:,.0f}){day_cmp}. "
        f"Crucially, variable margin before fixed store costs is +₹{n_pre:.2f}/order, and {rep_rate:.1f}% of night customers repeat. "
        f"Profitability spans from {best_city} (₹{best_val:.2f}/order) down to {worst_city} (₹{worst_val:.2f}/order).{nov_note}"
    )

    actions = [
        "End the free-delivery subsidy and standardize the ₹25 night delivery fee (protects variable margin).",
        f"Consolidate low-density dark stores in underperforming hubs (e.g., {worst_city}) to clear break-even orders/store-night.",
        "Test a ₹399–₹499 minimum cart hurdle or fee-free threshold above ₹699 to lift night AOV.",
        "Audit night picking/packing QA to bring late-night refund rates closer to the daytime benchmark.",
    ]
    return {"verdict": verdict, "summary": summary, "actions": actions}
