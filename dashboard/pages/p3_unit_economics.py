"""Page 3: Unit Economics & Profitability."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.components.data_service import apply_filters, fmt_inr, kpi_card, style_plotly
from src.config import COLORS
from src.unit_economics import build_revenue_waterfall


def render(bundle: dict, filters: dict) -> None:
    st.title("Unit Economics & Profitability")
    st.caption("Full P&L decomposition from Gross GMV to fully loaded Contribution Margin.")

    df_all = apply_filters(bundle["cleaned"], filters)
    post = df_all.loc[df_all["since_launch"]]
    post_night = post.loc[post["is_night"]]

    if len(post) == 0:
        st.warning("No post-launch orders match current filters.")
        return

    # KPI strip
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.markdown(kpi_card("Gross GMV", fmt_inr(post["gmv"].sum()), f"Discounts: {fmt_inr(post['discount'].sum())}", "neutral"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Net Revenue", fmt_inr(post["net_revenue"].sum()), f"₹{post['net_revenue'].mean():.2f}/order", "neutral"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Rider + Pkg Cost", fmt_inr((post["rider_cost"] + post["packaging_cost"]).sum()), f"₹{(post['rider_cost']+post['packaging_cost']).mean():.2f}/order", "day"), unsafe_allow_html=True)
    c4.markdown(kpi_card("Night Store Cost", fmt_inr(post["night_store_cost_allocated"].sum()), f"₹{post_night['night_store_cost_allocated'].mean():.2f}/night ord" if len(post_night) else "—", "night"), unsafe_allow_html=True)
    tot_cm = post["contribution_margin"].sum()
    c5.markdown(kpi_card("Contribution Margin", fmt_inr(tot_cm), f"₹{post['contribution_margin'].mean():.2f}/order", "positive" if tot_cm >= 0 else "negative"), unsafe_allow_html=True)

    st.write("")
    wf_choice = st.radio("Waterfall scope", ["Night Orders Only (Post-Launch)", "Day Orders Only (Post-Launch)", "All Post-Launch Orders"], horizontal=True)
    wf_df = post_night if "Night" in wf_choice else (post.loc[~post["is_night"]] if "Day" in wf_choice else post)
    if len(wf_df) > 0:
        wf = build_revenue_waterfall(wf_df)
        # Compact waterfall excluding huge COGS? Show per-order waterfall from Net Rev for super clarity + full table!
        c_l, c_r = st.columns([1.3, 1])
        with c_l:
            n_ord = len(wf_df)
            steps = [
                ("Goods GP (22%)", wf_df["goods_revenue"].sum() / n_ord, "absolute"),
                ("+ Delivery Fee", wf_df["delivery_revenue"].sum() / n_ord, "relative"),
                ("Net Revenue", wf_df["net_revenue"].sum() / n_ord, "total"),
                ("− Rider Cost", -wf_df["rider_cost"].sum() / n_ord, "relative"),
                ("− Packaging (₹7)", -wf_df["packaging_cost"].sum() / n_ord, "relative"),
                ("CM pre-Store", wf_df["cm_before_store_cost"].sum() / n_ord, "total"),
                ("− Night Store", -wf_df["night_store_cost_allocated"].sum() / n_ord, "relative"),
                ("Final CM / Ord", wf_df["contribution_margin"].sum() / n_ord, "total"),
            ]
            fig = go.Figure(go.Waterfall(
                x=[s[0] for s in steps],
                y=[round(s[1], 2) for s in steps],
                measure=[s[2] for s in steps],
                text=[f"₹{s[1]:.2f}" for s in steps],
                textposition="outside",
                increasing={"marker": {"color": COLORS["positive"]}},
                decreasing={"marker": {"color": COLORS["negative"]}},
                totals={"marker": {"color": COLORS["primary"]}},
            ))
            fig.update_layout(title=f"Per-Order Contribution Margin Bridge ({wf_choice})", yaxis_title="₹ / Order")
            st.plotly_chart(style_plotly(fig, 390), use_container_width=True)
        with c_r:
            st.markdown("##### Full P&L Waterfall (GMV → CM)")
            disp = wf[["step", "amount_inr", "per_order_inr", "pct_of_gmv"]].copy()
            disp["amount_inr"] = disp["amount_inr"].map(lambda v: f"₹{v:,.0f}")
            disp["per_order_inr"] = disp["per_order_inr"].map(lambda v: f"₹{v:,.2f}")
            disp["pct_of_gmv"] = disp["pct_of_gmv"].map(lambda v: f"{v:.2f}%")
            disp.columns = ["Line Item", "Total (₹)", "Per Order (₹)", "% of GMV"]
            st.dataframe(disp, hide_index=True, use_container_width=True, height=350)

    # Hourly profitability & City comparison
    col1, col2 = st.columns(2)
    with col1:
        hr = post.groupby(["hour_ist", "day_part"], as_index=False).agg(
            orders=("order_id", "count"),
            cm_per_order=("contribution_margin", "mean"),
            rider_cost=("rider_cost", "mean"),
        ).sort_values("hour_ist")
        fig_h = px.bar(
            hr, x="hour_ist", y="cm_per_order", color="day_part",
            color_discrete_map={"Night": COLORS["night"], "Day": COLORS["day"]},
            title="Hourly Contribution Margin per Order (00–23 IST)",
            labels={"hour_ist": "Hour (IST)", "cm_per_order": "CM / Order (₹)"},
        )
        fig_h.add_hline(y=0, line_color="#DC2626", line_dash="dash")
        fig_h.update_xaxes(dtick=1)
        st.plotly_chart(style_plotly(fig_h), use_container_width=True)

    with col2:
        cd = post.groupby(["city", "day_part"], as_index=False).agg(
            cm_per_order=("contribution_margin", "mean"),
            cm_before_store=("cm_before_store_cost", "mean"),
        )
        fig_c = px.bar(
            cd, x="city", y="cm_per_order", color="day_part", barmode="group", text_auto=".2f",
            color_discrete_map={"Night": COLORS["night"], "Day": COLORS["day"]},
            title="City Profitability: Night vs Day CM / Order (₹)",
            labels={"city": "City", "cm_per_order": "CM / Order (₹)"},
        )
        fig_c.add_hline(y=0, line_color="#0F172A", line_width=1)
        st.plotly_chart(style_plotly(fig_c), use_container_width=True)

    # Store-level drill-down (night)
    if len(post_night):
        st.markdown("### Dark-Store Night Profitability Drill-Down (All 16 Night-Enabled Stores)")
        st_df = post_night.groupby(["store_id", "city"], as_index=False).agg(
            night_orders=("order_id", "count"),
            aov=("gmv", "mean"),
            net_rev_ord=("net_revenue", "mean"),
            cm_pre_store=("cm_before_store_cost", "mean"),
            store_cost_ord=("night_store_cost_allocated", "mean"),
            cm_per_order=("contribution_margin", "mean"),
            total_cm=("contribution_margin", "sum"),
        ).sort_values("cm_per_order")
        st_df["orders_per_night"] = st_df["night_orders"] / max(post_night["order_date"].nunique(), 1)
        fig_s = px.bar(
            st_df, x="store_id", y="cm_per_order", color="city", text_auto=".1f",
            title="Night CM per Order by Store (₹) — Sorted Worst to Best",
            labels={"store_id": "Store ID", "cm_per_order": "CM / Night Order (₹)"},
            color_discrete_sequence=[COLORS["negative"], COLORS["day"], COLORS["accent"], COLORS["primary"]],
        )
        fig_s.add_hline(y=0, line_color="#0F172A", line_width=1)
        st.plotly_chart(style_plotly(fig_s, 360), use_container_width=True)
        st.dataframe(st_df.round(2), hide_index=True, use_container_width=True)
        st.download_button("Export Store Profitability CSV", st_df.round(2).to_csv(index=False).encode("utf-8"), "zippto_store_night_profitability.csv", "text/csv")

    # Bonus: Break-even sensitivity, rider efficiency & pre/post daytime cannibalization check
    bonus = bundle.get("bonus", {})
    if bonus:
        st.markdown("---")
        b_col1, b_col2 = st.columns(2)
        if "breakeven" in bonus:
            with b_col1:
                st.markdown("### Break-Even Sensitivity (Orders / Store-Night)")
                st.caption("Fixed night store cost ₹2,300/night, ₹58 rider, ₹7 pkg, 22% margin, actual avg discount rate.")
                st.dataframe(bonus["breakeven"], hide_index=True, use_container_width=True)
        if "efficiency" in bonus:
            with b_col2:
                st.markdown("### Night Rider & Store Operational Efficiency")
                eff_f = bonus["efficiency"].loc[bonus["efficiency"]["city"].isin(filters["cities"])]
                st.dataframe(eff_f, hide_index=True, use_container_width=True)
        if "pre_post_day" in bonus:
            st.markdown("### Pre-Launch vs Post-Launch Daytime Benchmark (Cannibalization Check)")
            st.dataframe(bonus["pre_post_day"], hide_index=True, use_container_width=True)
