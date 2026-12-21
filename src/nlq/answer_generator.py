"""Natural-language answer synthesis and KPI card extraction."""
from __future__ import annotations

from typing import Any
import pandas as pd

from src.nlq.metric_catalog import METRIC_CATALOG
from src.nlq.query_executor import ExecutionResult


def fmt_metric(val: float, fmt: str) -> str:
    """Format a calculated value cleanly according to metric catalog definition."""
    if pd.isna(val):
        return "—"
    if fmt == "int":
        return f"{int(round(val)):,}"
    if fmt == "inr":
        sign = "-" if val < 0 else ""
        return f"{sign}₹{abs(val):,.0f}"
    if fmt == "inr2":
        sign = "-" if val < 0 else ""
        return f"{sign}₹{abs(val):,.2f}"
    if fmt == "pct":
        return f"{val:.2f}%"
    if fmt == "float4":
        return f"{val:.4f}"
    return f"{val:,.2f}"


def generate_answer(exec_res: ExecutionResult) -> tuple[str, str, list[dict[str, str]]]:
    """Return (headline_markdown, explanation_markdown, kpi_cards)."""
    plan = exec_res.plan

    # Non-executable statuses (distinct helpful behavior per prompt Section 9)
    if plan.status == "empty":
        return plan.error_detail or "Please enter a question.", "Try asking about orders, sales, profitability, customers, SLA, or the experiment.", []
    if plan.status == "blocked":
        return "**Request Blocked — Security Policy**", plan.error_detail or "Destructive SQL is disabled.", []
    if plan.status == "missing_data":
        return "**Data Not Available**", f"{plan.error_detail} Please ask about metrics present in the Zippto Night Owl dataset (orders, GMV, discounts, refunds, delivery SLA, costs, customers, stores, or experiment arms).", []
    if plan.status == "ambiguous":
        return "**Clarification Needed**", plan.clarification_question or "Please specify which metric you want to analyze.", []
    if plan.status == "unsupported":
        return "**Cannot Execute Request**", plan.error_detail or "Unsupported operation.", []

    tbl = exec_res.table
    if tbl is None or len(tbl) == 0:
        reason = exec_res.metadata.get("empty_reason", "No matching records were found for these filters.")
        return "**No Matching Records**", reason, []

    meta = exec_res.metadata
    kpis: list[dict[str, str]] = []

    # -------- SPECIAL HANDLERS --------
    if plan.special_handler == "explain_previous":
        if meta.get("no_prev"):
            return "**No Previous Answer to Explain**", "Ask any business question first, then follow up with *'How did you calculate this?'* or *'Which filters were applied?'*.", []
        headline = "**Provenance & Methodology of Your Previous Answer**"
        expl = (
            f"Below is the exact record count, filter scope, calculation methodology, and PostgreSQL SQL "
            f"that produced the previous answer."
        )
        return headline, expl, [{"label": "Records Included", "value": f"{exec_res.row_count_used:,}"}]

    if plan.special_handler == "business_recommendation":
        es = meta["exec_summary"]
        headline = f"**Recommended Action: {es['verdict']}**"
        actions_str = " | ".join(f"{i+1}. {a}" for i, a in enumerate(es["actions"][:3]))
        expl = f"{es['summary']}\n\n**Top Actions:** {actions_str}"
        kpis = [
            {"label": "Verdict", "value": es["verdict"]},
            {"label": "Insights Generated", "value": str(len(meta["insights"]))},
            {"label": "Orders Analyzed", "value": f"{exec_res.row_count_used:,}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "weekly_growth":
        pm = meta["metric_key"]
        mdef = METRIC_CATALOG[pm]
        valid_g = tbl.dropna(subset=["wow_growth_pct"])
        if len(valid_g) > 0:
            last_row = valid_g.iloc[-1]
            best_row = valid_g.loc[valid_g["wow_growth_pct"].idxmax()]
            headline = (
                f"Latest weekly **{mdef.label}** growth ({last_row['week']}): **{last_row['wow_growth_pct']:+.2f}% WoW** "
                f"(value: **{fmt_metric(float(last_row[pm]), mdef.fmt)}**)."
            )
            expl = (
                f"Strongest weekly jump was **{best_row['week']}** ({best_row['wow_growth_pct']:+.2f}% WoW) "
                f"across **{exec_res.row_count_used:,}** delivered orders."
            )
            kpis = [
                {"label": f"Latest ({last_row['week']})", "value": fmt_metric(float(last_row[pm]), mdef.fmt)},
                {"label": "Latest WoW %", "value": f"{last_row['wow_growth_pct']:+.2f}%"},
                {"label": f"Peak Jump ({best_row['week']})", "value": f"{best_row['wow_growth_pct']:+.2f}%"},
            ]
        else:
            headline = f"Weekly **{mdef.label}** trend computed ({len(tbl)} week(s))."
            expl = "At least 2 weeks are required to compute week-over-week growth."
            kpis = []
        return headline, expl, kpis

    if plan.special_handler == "repeat_trend":
        first, last = tbl.iloc[0], tbl.iloc[-1]
        delta = last["repeat_customers"] - first["repeat_customers"]
        direction = "increasing" if delta > 0 else ("decreasing" if delta < 0 else "flat")
        headline = (
            f"Weekly repeat customers are **{direction}** ({int(first['repeat_customers']):,} in {first['week']} "
            f"→ {int(last['repeat_customers']):,} in {last['week']}, **{delta:+,.0f}**)."
        )
        expl = (
            f"Within-week repeat rate moved from **{first['repeat_rate_pct']:.2f}%** ({first['week']}) "
            f"to **{last['repeat_rate_pct']:.2f}%** ({last['week']})."
        )
        kpis = [
            {"label": f"{first['week']} Repeat Cust", "value": f"{int(first['repeat_customers']):,}"},
            {"label": f"{last['week']} Repeat Cust", "value": f"{int(last['repeat_customers']):,}"},
            {"label": "Latest Repeat Rate", "value": f"{last['repeat_rate_pct']:.2f}%"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "data_quality":
        dq = meta["dq"]
        headline = (
            f"**{int(dq['cleaned_delivered_orders']):,} cleaned delivered orders** retained from "
            f"**{int(dq['raw_orders_rows']):,} raw rows** (reconciliation diff = {int(dq['reconciliation_check_diff'])})."
        )
        expl = (
            f"Cleaning removed **{int(dq['total_duplicate_rows_removed']):,}** duplicates "
            f"({int(dq['exact_duplicates_raw']):,} exact + {int(dq['normalized_only_duplicates_removed']):,} normalized across city/UTC-IST), "
            f"converted **{int(dq['utc_rows_in_raw']):,}** UTC rows to IST, removed **{int(dq['test_orders_removed_after_dedup']):,}** test orders "
            f"and **{int(dq['cancelled_orders_excluded']):,}** cancelled orders, and linked **{int(dq['refund_rows_separated']):,}** refunds."
        )
        kpis = [
            {"label": "Raw Rows", "value": f"{int(dq['raw_orders_rows']):,}"},
            {"label": "Duplicates Removed", "value": f"{int(dq['total_duplicate_rows_removed']):,}"},
            {"label": "UTC Rows Fixed", "value": f"{int(dq['utc_rows_in_raw']):,}"},
            {"label": "Clean Delivered", "value": f"{int(dq['cleaned_delivered_orders']):,}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "forecast":
        fc = meta["forecast_obj"]
        f_df = fc["forecast"]
        tot = f_df["forecast_orders"].sum()
        headline = (
            f"Projected 4-week night demand (W17–W20): **{tot:,.0f} orders** "
            f"(~**{tot/4:,.0f}/week**) using **{fc['best_model']}**."
        )
        expl = (
            f"Selected via lowest chronological holdout RMSE on W15–W16 "
            f"(`RMSE = {fc['comparison'].iloc[0]['RMSE']:.1f}`). "
            f"Note: only 8 post-launch weeks exist, so 95% intervals widen across W17–W20 and policy changes (e.g., ending free delivery) are not modeled."
        )
        kpis = [
            {"label": "Best Model", "value": fc["best_model"]},
            {"label": "Holdout RMSE", "value": f"{fc['comparison'].iloc[0]['RMSE']:.1f}"},
            {"label": "4-Week Forecast", "value": f"{tot:,.0f}"},
            {"label": "Avg / Week", "value": f"{tot/4:,.0f}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "why_night_loses":
        cm = meta["cm_per_order"]
        pre = meta["cm_pre_store"]
        sc = meta["store_cost_per_order"]
        tot = meta["total_cm"]
        headline = (
            f"**Fixed dark-store cost ({fmt_metric(sc, 'inr2')}/order) turns variable-margin-positive "
            f"night orders ({fmt_metric(pre, 'inr2')}/order) into a {fmt_metric(cm, 'inr2')}/order loss.**"
        )
        worst = tbl.iloc[0]
        expl = (
            f"Across **{exec_res.row_count_used:,}** night orders, total contribution margin is **{fmt_metric(tot, 'inr')}**. "
            f"Night fulfillment actually earns **+{fmt_metric(pre, 'inr2')}/order** *before* fixed store cost — even with ₹58 rider cost, "
            f"₹{meta['avg_delivery_fee']:.2f} avg delivery fee (due to 50% free-delivery waiver), and ₹{meta['aov']:.0f} AOV. "
            f"Low store density drives the loss: **{worst['city']}** bears **{fmt_metric(worst['store_cost_per_ord'], 'inr2')}/order** in fixed store cost."
        )
        kpis = [
            {"label": "Pre-Store CM / Ord", "value": fmt_metric(pre, "inr2")},
            {"label": "Store Cost / Ord", "value": fmt_metric(-sc, "inr2")},
            {"label": "Final CM / Ord", "value": fmt_metric(cm, "inr2")},
            {"label": "Total Night CM", "value": fmt_metric(tot, "inr")},
        ]
        return headline, expl, kpis

    if plan.special_handler == "what_if_store_cost":
        red = meta["reduction_pct"]
        curr_tot = tbl["current_total_cm"].sum()
        new_tot = tbl["new_total_cm"].sum()
        savings = tbl["savings_inr"].sum()
        verdict = "turns **profitable**" if new_tot >= 0 else "remains **negative**"
        headline = (
            f"Reducing night store costs by **{red:.0f}%** saves **{fmt_metric(savings, 'inr')}** "
            f"and shifts total night CM from **{fmt_metric(curr_tot, 'inr')}** to **{fmt_metric(new_tot, 'inr')}** — "
            f"Night Owl {verdict} overall."
        )
        profitable_cities = tbl.loc[tbl["new_total_cm"] >= 0, "city"].tolist()
        expl = (
            f"Holding order volume and pricing constant, cities profitable under this scenario: "
            f"**{', '.join(profitable_cities) if profitable_cities else 'None'}**."
        )
        kpis = [
            {"label": "Cost Reduction", "value": f"{red:.0f}%"},
            {"label": "Fixed Cost Saved", "value": fmt_metric(savings, "inr")},
            {"label": "Current Night CM", "value": fmt_metric(curr_tot, "inr")},
            {"label": "Scenario Night CM", "value": fmt_metric(new_tot, "inr")},
        ]
        return headline, expl, kpis

    if plan.special_handler == "experiment":
        t = tbl.loc[tbl["experiment_group"] == "free_delivery"].iloc[0]
        c = tbl.loc[tbl["experiment_group"] == "control"].iloc[0]
        lift = meta["lift_pct"]
        p_ord = meta["p_orders"]
        p_conv = meta["p_conv"]
        sig_ord = "statistically significant" if p_ord < 0.05 else "not statistically significant"
        sig_conv = "statistically significant" if p_conv < 0.05 else "not statistically significant"
        headline = (
            f"Free delivery lifts night orders/assigned user by **{lift:+.2f}%** "
            f"({t['orders_per_user']:.4f} vs {c['orders_per_user']:.4f}, *p* = `{p_ord:.2e}`, **{sig_ord}**)."
        )
        expl = (
            f"Unique night conversion is **{t['conversion_pct']:.2f}%** vs **{c['conversion_pct']:.2f}%** "
            f"(*p* = `{p_conv:.3f}`, {sig_conv}). Crucially, **incremental variable CM (pre-store) is "
            f"{fmt_metric(t['cm_pre_store_per_user'], 'inr2')} vs {fmt_metric(c['cm_pre_store_per_user'], 'inr2')} per assigned user** — "
            f"statistical significance on volume does **not** mean commercial profitability."
        )
        kpis = [
            {"label": "Order Lift (ITT)", "value": f"{lift:+.2f}%"},
            {"label": "Orders p-value", "value": f"{p_ord:.2e}"},
            {"label": "Free vs Ctrl Conv", "value": f"{t['conversion_pct']:.1f}% vs {c['conversion_pct']:.1f}%"},
            {"label": "Pre-Store CM / User", "value": f"₹{t['cm_pre_store_per_user']:.2f} vs ₹{c['cm_pre_store_per_user']:.2f}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "novelty":
        first, last = tbl.iloc[0], tbl.iloc[-1]
        headline = (
            f"Strong **novelty decay** observed: weekly order lift fell from **{first['lift_pct']:+.2f}%** "
            f"({first['week_label']}) to **{last['lift_pct']:+.2f}%** ({last['week_label']})."
        )
        expl = "Free delivery created an initial burst of repeat trials that faded steadily over the 8-week post-launch period."
        kpis = [
            {"label": f"{first['week_label']} Lift", "value": f"{first['lift_pct']:+.2f}%"},
            {"label": f"{last['week_label']} Lift", "value": f"{last['lift_pct']:+.2f}%"},
            {"label": "Peak Lift", "value": f"{tbl['lift_pct'].max():+.2f}%"},
            {"label": "Latest Free Orders/U", "value": f"{last['free_orders_per_user']:.4f}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "night_day_cohorts":
        nc = tbl.loc[tbl["cohort"] == "Night Customers"].iloc[0]
        nnc = tbl.loc[tbl["cohort"] == "Non-Night Customers"].iloc[0]
        headline = (
            f"**{meta['night_customer_count']:,} night customers** also placed daytime orders — "
            f"averaging **{nc['day_orders_per_active_cust']:.2f}** daytime orders per active customer "
            f"vs **{nnc['day_orders_per_active_cust']:.2f}** for non-night customers."
        )
        expl = (
            "Observational cohort averages do **not** prove causation (selection bias). "
            "Check the randomized free-delivery experiment to isolate true causal daytime spillover."
        )
        kpis = [
            {"label": "Night Cust Day Ord", "value": f"{nc['day_orders_per_active_cust']:.2f}"},
            {"label": "Non-Night Day Ord", "value": f"{nnc['day_orders_per_active_cust']:.2f}"},
            {"label": "Night Cust Day AOV", "value": f"₹{nc['day_aov']:.0f}"},
            {"label": "Day Repeat (Night C)", "value": f"{nc['day_repeat_rate_pct']:.1f}%"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "repeat_overview":
        rate = meta["repeat_rate_pct"]
        n_rep, n_tot = meta["repeat_customers"], meta["total_customers"]
        window_lbl = (plan.day_part or "overall").lower()
        headline = (
            f"The **{window_lbl} repeat rate is {rate:.2f}%** "
            f"(**{n_rep:,}** of **{n_tot:,}** customers placed 2 or more delivered orders)."
        )
        expl = "Strong repeat behavior indicates genuine product utility among adopters, though pricing & store density must be profitable to scale."
        kpis = [
            {"label": "Repeat Rate", "value": f"{rate:.2f}%"},
            {"label": "Repeat Customers", "value": f"{n_rep:,}"},
            {"label": "Total Active Cust", "value": f"{n_tot:,}"},
            {"label": "Orders Analyzed", "value": f"{exec_res.row_count_used:,}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "first_vs_last_4w":
        r1, r2 = tbl.iloc[0], tbl.iloc[1]
        pm = plan.metrics[0]
        mdef = METRIC_CATALOG[pm]
        v1, v2 = float(r1[pm]), float(r2[pm])
        pct = ((v2 - v1) / abs(v1) * 100) if v1 != 0 else 0.0
        headline = (
            f"**{mdef.label}** shifted from **{fmt_metric(v1, mdef.fmt)}** (W09–W12) to "
            f"**{fmt_metric(v2, mdef.fmt)}** (W13–W16), a change of **{pct:+.2f}%**."
        )
        expl = f"Comparing the first 4 post-launch weeks ({r1['period_slice']}) against the most recent 4 weeks ({r2['period_slice']})."
        kpis = [
            {"label": f"W09–W12 {mdef.label}", "value": fmt_metric(v1, mdef.fmt)},
            {"label": f"W13–W16 {mdef.label}", "value": fmt_metric(v2, mdef.fmt)},
            {"label": "Change (%)", "value": f"{pct:+.2f}%"},
        ]
        return headline, expl, kpis

    # -------- GENERAL DYNAMIC QUERY --------
    pm = plan.metrics[0]
    mdef = METRIC_CATALOG[pm]

    if meta.get("scalar"):
        val = float(tbl.iloc[0][pm])
        headline = f"**{mdef.label}: {fmt_metric(val, mdef.fmt)}**"
        extra = [
            f"{METRIC_CATALOG[m].label}: **{fmt_metric(float(tbl.iloc[0][m]), METRIC_CATALOG[m].fmt)}**"
            for m in plan.metrics[1:]
        ]
        expl = (
            (f"Additional metrics — {', '.join(extra)}. " if extra else "")
            + f"Computed over **{exec_res.row_count_used:,}** cleaned delivered orders."
        )
        kpis = [
            {"label": METRIC_CATALOG[m].label, "value": fmt_metric(float(tbl.iloc[0][m]), METRIC_CATALOG[m].fmt)}
            for m in plan.metrics[:4]
        ]
        return headline, expl, kpis

    # Grouped / ranked / comparison table
    dim0 = plan.dimensions[0]
    sorted_tbl = tbl.sort_values(pm, ascending=(plan.sort_dir == "asc"))
    top_row = sorted_tbl.iloc[0]
    top_label = str(top_row[dim0])
    top_val = float(top_row[pm])
    adj = "lowest" if plan.sort_dir == "asc" else "highest"

    if plan.is_comparison and len(tbl) == 2:
        a, b = tbl.iloc[0], tbl.iloc[1]
        va, vb = float(a[pm]), float(b[pm])
        diff = va - vb
        pct = (diff / abs(vb) * 100) if vb != 0 else 0.0
        headline = (
            f"**{a[dim0]}** vs **{b[dim0]}** ({mdef.label}): "
            f"**{fmt_metric(va, mdef.fmt)}** vs **{fmt_metric(vb, mdef.fmt)}** "
            f"(diff: **{fmt_metric(diff, mdef.fmt)}**, **{pct:+.2f}%**)."
        )
        expl = f"Direct side-by-side comparison computed over **{exec_res.row_count_used:,}** cleaned delivered orders."
        kpis = [
            {"label": f"{a[dim0]} ({mdef.label})", "value": fmt_metric(va, mdef.fmt)},
            {"label": f"{b[dim0]} ({mdef.label})", "value": fmt_metric(vb, mdef.fmt)},
            {"label": "Difference", "value": f"{pct:+.2f}%"},
        ]
    else:
        if plan.sort_dir == "asc" and mdef.is_profitability and top_val < 0:
            adj_phrase = "most negative"
        else:
            adj_phrase = adj
        headline = f"**Answer: {top_label}** ({adj_phrase} {mdef.label} at **{fmt_metric(top_val, mdef.fmt)}**)."
        if len(sorted_tbl) >= 2:
            runner = sorted_tbl.iloc[1]
            diff = top_val - float(runner[pm])
            expl = (
                f"**{top_label}** ranks #1 ({adj_phrase}) across {len(tbl)} groups in **{exec_res.row_count_used:,}** delivered orders, "
                f"ahead of **{runner[dim0]}** ({fmt_metric(float(runner[pm]), mdef.fmt)}, gap: {fmt_metric(diff, mdef.fmt)})."
            )
        else:
            expl = f"Computed over **{exec_res.row_count_used:,}** cleaned delivered orders."
        kpis = [
            {"label": f"{adj_phrase.title()} {dim0.replace('_', ' ').title()}", "value": top_label},
            {"label": mdef.label, "value": fmt_metric(top_val, mdef.fmt)},
            {"label": "Groups Compared", "value": str(len(tbl))},
            {"label": "Orders Used", "value": f"{exec_res.row_count_used:,}"},
        ]
    return headline, expl, kpis
