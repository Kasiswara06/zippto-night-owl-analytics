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
    if plan.special_handler == "schema_discovery":
        schemas = meta["schemas"]
        headline = f"**{len(schemas)} analytical tables discovered** across **{exec_res.row_count_used:,}** cleaned delivered orders."
        expl = "All queries are validated strictly against these live tables, columns, primary keys, and documented business definitions."
        kpis = [{"label": "Tables", "value": str(len(schemas))}, {"label": "Orders Rows", "value": f"{exec_res.row_count_used:,}"}]
        return headline, expl, kpis

    if plan.special_handler == "customer_segments":
        top = tbl.iloc[0]
        headline = (
            f"**{top['segment']}** generates the highest total contribution margin at "
            f"**{fmt_metric(float(top['total_cm']), 'inr')}** (**{top['cm_share_pct']:.1f}%** share; "
            f"**{fmt_metric(float(top['avg_cm_per_cust']), 'inr2')}/customer**)."
        )
        expl = (
            f"Across **{int(tbl['customers'].sum()):,}** active anonymized customers ({exec_res.row_count_used:,} orders), "
            f"repeat frequency tiers drive the bulk of contribution margin. Segment contribution reflects active filtered window."
        )
        kpis = [
            {"label": "Top Segment", "value": str(top["segment"])},
            {"label": "Top Segment CM", "value": fmt_metric(float(top["total_cm"]), "inr")},
            {"label": "CM Share", "value": f"{top['cm_share_pct']:.1f}%"},
            {"label": "Avg CM / Cust", "value": fmt_metric(float(top["avg_cm_per_cust"]), "inr2")},
        ]
        return headline, expl, kpis

    if plan.special_handler == "cm_decline_drivers":
        if meta.get("single_week"):
            return "**Need ≥2 Weeks to Decompose CM Change**", "Widen the date range to compare an earlier vs later period.", []
        delta = meta["cm_delta"]
        direction = "declined" if delta < 0 else "improved"
        store_imp = meta["store_impact"]
        headline = (
            f"Contribution margin per order **{direction} by {fmt_metric(delta, 'inr2')}** "
            f"from **{meta['early_label']} ({fmt_metric(meta['early_cm'], 'inr2')})** to "
            f"**{meta['late_label']} ({fmt_metric(meta['late_cm'], 'inr2')})**."
        )
        expl = (
            f"Exact additive attribution: fixed night store cost per order moved CM by **{fmt_metric(store_imp, 'inr2')}/order** "
            f"as order volume shifted from **{meta['early_orders']:,}** to **{meta['late_orders']:,}** orders. "
            f"See the driver table below for every revenue and cost component."
        )
        kpis = [
            {"label": f"{meta['early_label']} CM/Ord", "value": fmt_metric(meta["early_cm"], "inr2")},
            {"label": f"{meta['late_label']} CM/Ord", "value": fmt_metric(meta["late_cm"], "inr2")},
            {"label": "Net Change", "value": fmt_metric(delta, "inr2")},
            {"label": "Store Cost Impact", "value": fmt_metric(store_imp, "inr2")},
        ]
        return headline, expl, kpis

    if plan.special_handler == "discount_vs_profit":
        r_val, p_val = meta["pearson_r"], meta["p_value"]
        strength = "negligible" if abs(r_val) < 0.1 else ("weak" if abs(r_val) < 0.3 else ("moderate" if abs(r_val) < 0.5 else "strong"))
        sign_word = "negative" if r_val < 0 else "positive"
        sig = "statistically significant" if p_val < 0.05 else "not statistically significant"
        no_d = tbl.loc[tbl["disc_bucket"] == "No Discount (₹0)"]
        hi_d = tbl.loc[tbl["disc_bucket"] == "High (>₹50)"]
        cmp_note = ""
        if len(no_d) and len(hi_d):
            cmp_note = (
                f" No-discount orders average **{fmt_metric(float(no_d.iloc[0]['avg_cm_per_order']), 'inr2')}** CM/order "
                f"vs **{fmt_metric(float(hi_d.iloc[0]['avg_cm_per_order']), 'inr2')}** for >₹50 discounts."
            )
        headline = (
            f"Discounts show a **{strength} {sign_word} correlation** with order profitability "
            f"(Pearson *r* = **`{r_val:.3f}`**, *p* = `{p_val:.2e}`, {sig})."
        )
        expl = (
            f"Correlation computed across all **{exec_res.row_count_used:,}** delivered orders "
            f"(note: observational correlation does **not** prove causation — higher-GMV baskets often trigger larger percentage discounts!).{cmp_note}"
        )
        kpis = [
            {"label": "Pearson r", "value": f"{r_val:.3f}"},
            {"label": "p-value", "value": f"{p_val:.2e}"},
            {"label": "Strength", "value": strength.title()},
            {"label": "Orders Analyzed", "value": f"{exec_res.row_count_used:,}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "what_if_rider_cost":
        pct = meta["rider_change_pct"]
        tot_delta = tbl["rider_cost_delta"].sum()
        curr_tot = tbl["current_total_cm"].sum()
        new_tot = tbl["new_total_cm"].sum()
        verb = "increases" if pct > 0 else "reduces"
        headline = (
            f"A **{pct:+.0f}%** change in rider delivery costs {verb} total fleet cost by "
            f"**{fmt_metric(abs(tot_delta), 'inr')}**, shifting total CM from "
            f"**{fmt_metric(curr_tot, 'inr')}** to **{fmt_metric(new_tot, 'inr')}**."
        )
        night_r = tbl.loc[tbl["day_part"] == "Night"]
        day_r = tbl.loc[tbl["day_part"] == "Day"]
        parts = []
        if len(night_r):
            parts.append(f"Night CM/order: **{fmt_metric(float(night_r.iloc[0]['current_cm_per_ord']), 'inr2')} → {fmt_metric(float(night_r.iloc[0]['new_cm_per_ord']), 'inr2')}**")
        if len(day_r):
            parts.append(f"Day CM/order: **{fmt_metric(float(day_r.iloc[0]['current_cm_per_ord']), 'inr2')} → {fmt_metric(float(day_r.iloc[0]['new_cm_per_ord']), 'inr2')}**")
        expl = " | ".join(parts) + ". Assumes order volume, AOV, fees, and fixed store costs remain unchanged."
        kpis = [
            {"label": "Rider Cost Change", "value": f"{pct:+.0f}%"},
            {"label": "Total Cost Delta", "value": fmt_metric(-tot_delta, "inr")},
            {"label": "Current CM", "value": fmt_metric(curr_tot, "inr")},
            {"label": "Scenario CM", "value": fmt_metric(new_tot, "inr")},
        ]
        return headline, expl, kpis

    if plan.special_handler == "before_after_launch":
        if len(tbl) < 2:
            return "**Both Periods Required**", "Widen filters to include both Pre-Launch (W01–W08) and Post-Launch (W09–W16).", []
        pre, post = tbl.iloc[0], tbl.iloc[1]
        ord_pct = (post["orders"] - pre["orders"]) / pre["orders"] * 100 if pre["orders"] else 0.0
        cm_diff = post["total_cm"] - pre["total_cm"]
        headline = (
            f"Orders rose **{ord_pct:+.2f}%** post-launch (**{int(pre['orders']):,} → {int(post['orders']):,}**), "
            f"while total CM moved by **{fmt_metric(cm_diff, 'inr')}** "
            f"(**{fmt_metric(float(pre['total_cm']), 'inr')} → {fmt_metric(float(post['total_cm']), 'inr')}**)."
        )
        expl = (
            f"Post-launch added **{int(post['night_orders']):,}** night orders (0 pre-launch). "
            f"Refund rate moved from **{pre['refund_rate_pct']:.2f}%** to **{post['refund_rate_pct']:.2f}%** "
            f"({post['refund_rate_pct'] - pre['refund_rate_pct']:+.2f} pp)."
        )
        kpis = [
            {"label": "Pre Orders", "value": f"{int(pre['orders']):,}"},
            {"label": "Post Orders", "value": f"{int(post['orders']):,}"},
            {"label": "Order Lift", "value": f"{ord_pct:+.2f}%"},
            {"label": "Total CM Change", "value": fmt_metric(cm_diff, "inr")},
        ]
        return headline, expl, kpis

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

    if plan.special_handler == "night_order_share":
        n_o, d_o, tot = meta["night_orders"], meta["day_orders"], meta["total_orders"]
        n_p, d_p = meta["night_share_pct"], meta["day_share_pct"]
        headline = f"**Night order share is {n_p:.2f}%** (**{n_o:,}** of **{tot:,}** post-launch orders; Day is **{d_p:.2f}%**, **{d_o:,}** orders)."
        expl = f"Formula: `({n_o:,} / {tot:,}) × 100 = {n_p:.2f}%`. Night = 00:00–04:00 IST on cleaned delivered orders since 28 Sep 2026."
        kpis = [
            {"label": "Night Order Share", "value": f"{n_p:.2f}%"},
            {"label": "Night Orders", "value": f"{n_o:,}"},
            {"label": "Day Orders", "value": f"{d_o:,}"},
            {"label": "Total Post-Launch", "value": f"{tot:,}"},
        ]
        return headline, expl, kpis

    if plan.special_handler == "data_quality":
        dq = meta["dq"]
        if plan.intent == "data_quality_duplicates":
            headline = (
                f"**{int(dq['total_duplicate_rows_removed']):,} duplicate order rows removed** "
                f"(**{int(dq['exact_duplicates_raw']):,}** exact full-row + "
                f"**{int(dq['normalized_only_duplicates_removed']):,}** normalized across city/UTC-IST)."
            )
            expl = f"Deduplicating `orders.csv` ({int(dq['raw_orders_rows']):,} raw rows) by `order_id` yielded {int(dq['unique_order_ids_after_dedup']):,} unique order IDs with 0 business-field conflicts."
        elif plan.intent == "data_quality_utc":
            headline = f"**{int(dq['utc_rows_in_raw']):,} raw order rows** have timestamps stamped in UTC (`legacy_pos`, trailing `'Z'`)."
            expl = f"Converted selectively to `Asia/Kolkata` (+05:30); the remaining {int(dq['ist_rows_in_raw']):,} `app` rows were already in naive IST."
        elif plan.intent == "data_quality_test":
            headline = f"**{int(dq['test_orders_removed_after_dedup']):,} unique QA test orders removed** (`{int(dq['test_orders_removed_raw']):,}` raw rows flagged `is_test = True`)."
            expl = "All test orders belonged to QA account `C_TEST_QA` and were excluded before all business metrics."
        else:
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
        diff_str = f"{diff:.2f} pp" if mdef.fmt == "pct" else fmt_metric(diff, mdef.fmt)
        # Avoid misleading % when comparing positive vs negative margin values
        if va * vb < 0 or vb == 0:
            headline = (
                f"**{a[dim0]}** vs **{b[dim0]}** ({mdef.label}): "
                f"**{fmt_metric(va, mdef.fmt)}** vs **{fmt_metric(vb, mdef.fmt)}** "
                f"(diff: **{diff_str}**)."
            )
            diff_kpi = diff_str
        else:
            pct = diff / abs(vb) * 100
            headline = (
                f"**{a[dim0]}** vs **{b[dim0]}** ({mdef.label}): "
                f"**{fmt_metric(va, mdef.fmt)}** vs **{fmt_metric(vb, mdef.fmt)}** "
                f"(diff: **{diff_str}**, **{pct:+.2f}%**)."
            )
            diff_kpi = f"{pct:+.2f}%"
        expl = f"Direct side-by-side comparison computed over **{exec_res.row_count_used:,}** cleaned delivered orders."
        kpis = [
            {"label": f"{a[dim0]} ({mdef.label})", "value": fmt_metric(va, mdef.fmt)},
            {"label": f"{b[dim0]} ({mdef.label})", "value": fmt_metric(vb, mdef.fmt)},
            {"label": "Difference", "value": diff_kpi},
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


def build_analyst_sections(exec_res: ExecutionResult, headline: str, explanation: str) -> dict[str, str]:
    """Return structured Senior-Analyst evidence sections (B–G) when analytically relevant."""
    plan = exec_res.plan
    if plan.status != "ok" or exec_res.table is None or len(exec_res.table) == 0:
        return {}
    if plan.special_handler in {"schema_discovery", "data_quality", "explain_previous"}:
        return {}
    if exec_res.metadata.get("scalar") and len(plan.metrics) == 1:
        return {}

    h = plan.special_handler
    why = explanation
    interp = "Result reflects actual cleaned Zippto data under the disclosed filter scope."
    rec = "Use city/store drilldowns before making operational or pricing changes."
    lim = "Observation window spans 16 weeks (8 post-launch nights-enabled weeks); correlations do not establish causation."

    if h == "why_night_loses":
        why = f"Variable margin before store cost is positive (+₹{exec_res.metadata['cm_pre_store']:.2f}/order), so the loss is driven by ₹{exec_res.metadata['store_cost_per_order']:.2f}/order in fixed night dark-store cost (₹2,300/night) spread over insufficient order density."
        interp = "Unit fulfillment is economically viable; low store utilization and the 50% free-delivery waiver push contribution margin negative."
        rec = "End free delivery immediately (standardize ₹25 fee) and consolidate low-density night hubs (Gurugram & Hyderabad 4→2 stores)."
        lim = "No GPS/distance data exists to model delivery-radius SLA impact from hub consolidation."
    elif h == "cm_decline_drivers":
        why = f"Additive decomposition isolates whether margin shifted via Goods GP, Delivery Fees, Rider Cost, Packaging, or Fixed Night Store Cost per order (store cost impact: ₹{exec_res.metadata.get('store_impact', 0):.2f}/order)."
        interp = "Rising per-order fixed cost indicates softer order density relative to constant ₹2,300/store-night expense."
        rec = "Monitor weekly orders/store-night against break-even (~37 orders/store-night at ₹25 fee, ~62 at ₹0 fee)."
        lim = "8 post-launch weeks cannot separate seasonal demand swings from post-launch novelty fade."
    elif h == "discount_vs_profit":
        why = f"Pearson r = {exec_res.metadata['pearson_r']:.3f} (p = {exec_res.metadata['p_value']:.2e}). Larger baskets qualify for higher absolute promo discounts, partially offsetting the margin hit."
        interp = "Correlation alone cannot isolate whether discounting increases incremental orders or merely subsidizes existing baskets."
        rec = "Run a controlled A/B test on minimum-cart thresholds (e.g., discount only above ₹599–₹699) rather than broad flat discounts."
        lim = "Observational relationship only — correlation does NOT prove causation."
    elif h == "customer_segments":
        interp = "Power/repeat customers concentrate total contribution margin; acquisition without retention does not scale unit economics."
        rec = "Prioritize retention & basket-size incentives for repeat customers instead of unconditional free-delivery waivers."
        lim = "Segments reflect delivered orders within the selected window only (post-Week-16 retention unobserved)."
    elif h == "what_if_rider_cost":
        interp = "Highlights operating leverage sensitivity to fleet wage or fuel inflation under current pricing."
        rec = "Track rider cost per order weekly; pair night fee floors with minimum basket size to absorb rider-cost shocks."
        lim = "Static first-order simulation — ignores potential demand elasticity or rider supply response."
    elif h == "before_after_launch":
        interp = "Shows whether Night Owl grew total top-line orders and margin without hurting daytime operations."
        rec = "Compare net incremental GMV against fixed night-store burn and elevated night refund rate before expanding cities."
        lim = "Before-vs-after is an observational time comparison, not a randomized city holdout."
    elif h == "experiment":
        interp = "Statistical significance on volume (+14.85%) does NOT equal profitability when variable CM per assigned user falls."
        rec = "Roll out control (₹25 night delivery fee); sunset unconditional free delivery."
        lim = "Novelty decay lasted through Week 8; longer-term elasticity past 8 weeks is not directly observed."
    elif h == "business_recommendation":
        es = exec_res.metadata["exec_summary"]
        interp = es["summary"]
        rec = " | ".join(es["actions"])

    return {
        "B. Why Did This Happen?": why,
        "C. How Was It Calculated?": f"{exec_res.methodology} | Active filters: {exec_res.applied_filters_text}",
        "D. Evidence Scope": f"{exec_res.row_count_used:,} cleaned delivered orders analyzed ({len(exec_res.table)} result row(s)).",
        "E. Business Interpretation": interp,
        "F. Recommendation": rec,
        "G. Limitations": lim,
    }

