"""Page 1: Executive Overview."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.components.data_service import apply_filters, fmt_inr, kpi_card, style_plotly
from src.config import COLORS
from src.nlq.insights_engine import generate_business_insights, generate_executive_summary


def render(bundle: dict, filters: dict) -> None:
    st.title("Executive Overview")
    st.caption("ZIPPTO NIGHT OWL — Are Late-Night Orders Making or Losing Money?")

    df_all = apply_filters(bundle["cleaned"], filters)
    post = df_all.loc[df_all["since_launch"]]
    post_night = post.loc[post["is_night"]]
    post_day = post.loc[~post["is_night"]]

    if len(post) == 0:
        st.warning("No post-launch delivered orders match your current filters.")
        return

    # KPI calculations (filtered)
    n_orders = len(post)
    gmv = post["gmv"].sum()
    net_gmv = post["net_gmv"].sum()
    night_share = len(post_night) / n_orders * 100
    n_aov = post_night["gmv"].mean() if len(post_night) else float("nan")
    d_aov = post_day["gmv"].mean() if len(post_day) else float("nan")
    n_cm = post_night["contribution_margin"].mean() if len(post_night) else float("nan")
    d_cm = post_day["contribution_margin"].mean() if len(post_day) else float("nan")
    n_cm_tot = post_night["contribution_margin"].sum()
    n_on_time = post_night["is_on_time"].mean() * 100 if len(post_night) else float("nan")
    if len(post_night):
        cc = post_night.groupby("customer_id")["order_id"].count()
        repeat_rate = (cc >= 2).mean() * 100
    else:
        repeat_rate = float("nan")

    # Row 1 KPIs
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.markdown(kpi_card("Delivered Orders (W9–W16)", f"{n_orders:,}", f"{len(df_all):,} across selected wks", "neutral"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Gross GMV", fmt_inr(gmv), f"Net GMV: {fmt_inr(net_gmv)}", "neutral"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Night Order Share", f"{night_share:.2f}%", f"{len(post_night):,} night orders", "night"), unsafe_allow_html=True)
    c4.markdown(kpi_card("Night vs Day AOV", f"₹{n_aov:,.0f}" if pd.notna(n_aov) else "—", f"Day: ₹{d_aov:,.0f}" if pd.notna(d_aov) else "Day: —", "night"), unsafe_allow_html=True)
    c5.markdown(kpi_card("Night On-Time SLA", f"{n_on_time:.1f}%" if pd.notna(n_on_time) else "—", f"vs Day {post_day['is_on_time'].mean()*100:.1f}%" if len(post_day) else "", "positive"), unsafe_allow_html=True)

    st.write("")
    c6, c7, c8, c9, c10 = st.columns(5)
    c6.markdown(kpi_card("Night CM / Order", f"₹{n_cm:,.2f}" if pd.notna(n_cm) else "—", f"Total: {fmt_inr(n_cm_tot)}", "negative" if (pd.notna(n_cm) and n_cm < 0) else "positive"), unsafe_allow_html=True)
    c7.markdown(kpi_card("Day CM / Order", f"₹{d_cm:,.2f}" if pd.notna(d_cm) else "—", f"Total: {fmt_inr(post_day['contribution_margin'].sum())}", "positive"), unsafe_allow_html=True)
    c8.markdown(kpi_card("Night Repeat Rate", f"{repeat_rate:.1f}%" if pd.notna(repeat_rate) else "—", "≥2 night orders since launch", "night"), unsafe_allow_html=True)
    n_refund = post_night["refund_gmv"].sum() / post_night["gmv"].sum() * 100 if len(post_night) and post_night["gmv"].sum() > 0 else float("nan")
    d_refund = post_day["refund_gmv"].sum() / post_day["gmv"].sum() * 100 if len(post_day) and post_day["gmv"].sum() > 0 else float("nan")
    c9.markdown(kpi_card("Night Refund Rate", f"{n_refund:.2f}%" if pd.notna(n_refund) else "—", f"vs Day {d_refund:.2f}%" if pd.notna(d_refund) else "", "negative"), unsafe_allow_html=True)
    n_pre_cm = post_night["cm_before_store_cost"].mean() if len(post_night) else float("nan")
    c10.markdown(kpi_card("Night Pre-Store CM/Ord", f"₹{n_pre_cm:,.2f}" if pd.notna(n_pre_cm) else "—", "Fixed store cost drives loss", "day"), unsafe_allow_html=True)

    exec_sum = generate_executive_summary(df_all, bundle["exp_weekly"])
    st.markdown(
        f"""
        <div class="verdict-box">
          <strong style="color:#991B1B;font-size:0.95rem;">AI EXECUTIVE SUMMARY — {exec_sum['verdict']}</strong><br/>
          <span style="color:#334155;font-size:0.9rem;">{exec_sum['summary']}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("AI Business Insights & Recommended Actions (Live from Active Filters)", expanded=False):
        insights = generate_business_insights(df_all, bundle["exp_weekly"])
        i_cols = st.columns(2)
        for idx, ins in enumerate(insights):
            badge_color = {
                "negative": COLORS["negative"],
                "positive": COLORS["positive"],
                "warning": COLORS["day"],
                "info": COLORS["primary"],
            }.get(ins["tone"], COLORS["primary"])
            i_cols[idx % 2].markdown(
                f"""
                <div style="background:#FFFFFF;border:1px solid #E2E8F0;border-left:4px solid {badge_color};
                            border-radius:6px;padding:10px 14px;margin-bottom:8px;">
                  <div style="font-size:0.7rem;font-weight:700;color:{badge_color};text-transform:uppercase;">{ins['category']}</div>
                  <div style="font-size:0.9rem;font-weight:700;color:#0F172A;margin:2px 0;">{ins['title']}</div>
                  <div style="font-size:0.82rem;color:#475569;">{ins['detail']}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.markdown("**Recommended Management Actions:**")
        for act in exec_sum["actions"]:
            st.markdown(f"- {act}")
        ins_df = pd.DataFrame(insights)
        st.download_button("Export Insights CSV", ins_df.to_csv(index=False).encode("utf-8"), "zippto_ai_insights.csv", "text/csv")

    # Charts Row 1: Weekly Orders & Weekly Contribution Margin
    col_l, col_r = st.columns(2)
    with col_l:
        wk = df_all.groupby(["week_num", "week_label", "day_part"], as_index=False).agg(
            orders=("order_id", "count"), gmv=("gmv", "sum")
        ).sort_values("week_num")
        fig = px.bar(
            wk, x="week_label", y="orders", color="day_part",
            color_discrete_map={"Night": COLORS["night"], "Day": COLORS["day"]},
            title="Weekly Delivered Orders (Night vs Day)",
            labels={"week_label": "Week", "orders": "Orders", "day_part": "Window"},
        )
        fig.add_vline(x=7.5, line_dash="dash", line_color="#DC2626", annotation_text="Night Launch (W09)")
        st.plotly_chart(style_plotly(fig), use_container_width=True)

    with col_r:
        wk_cm = post.groupby(["week_num", "week_label", "day_part"], as_index=False).agg(
            cm_per_order=("contribution_margin", "mean"),
            total_cm=("contribution_margin", "sum"),
        ).sort_values("week_num")
        fig2 = px.line(
            wk_cm, x="week_label", y="cm_per_order", color="day_part", markers=True,
            color_discrete_map={"Night": COLORS["night"], "Day": COLORS["day"]},
            title="Weekly Contribution Margin per Order (₹, Since Launch)",
            labels={"week_label": "Week", "cm_per_order": "CM / Order (₹)", "day_part": "Window"},
        )
        fig2.add_hline(y=0, line_dash="dash", line_color="#DC2626")
        st.plotly_chart(style_plotly(fig2), use_container_width=True)

    # Charts Row 2: City Night Profitability & Night vs Day Comparison
    col_l2, col_r2 = st.columns(2)
    with col_l2:
        if len(post_night):
            city_n = post_night.groupby("city", as_index=False).agg(
                night_orders=("order_id", "count"),
                cm_per_order=("contribution_margin", "mean"),
                total_cm=("contribution_margin", "sum"),
            ).sort_values("cm_per_order")
            city_n["color"] = city_n["cm_per_order"].apply(lambda v: "Profit" if v >= 0 else "Loss")
            fig3 = px.bar(
                city_n, x="city", y="cm_per_order", color="color", text_auto=".2f",
                color_discrete_map={"Profit": COLORS["positive"], "Loss": COLORS["negative"]},
                title="Night Contribution Margin per Order by City (₹)",
                labels={"city": "City", "cm_per_order": "CM / Night Order (₹)"},
            )
            fig3.add_hline(y=0, line_color="#0F172A", line_width=1)
            fig3.update_layout(showlegend=False)
            st.plotly_chart(style_plotly(fig3), use_container_width=True)
        else:
            st.info("Select 'Night' in Day / Night filter to view city night profitability.")

    with col_r2:
        wk_gmv = df_all.groupby(["week_num", "week_label", "day_part"], as_index=False).agg(
            gmv=("gmv", "sum")
        ).sort_values("week_num")
        fig4 = px.area(
            wk_gmv, x="week_label", y="gmv", color="day_part",
            color_discrete_map={"Night": COLORS["night"], "Day": COLORS["day"]},
            title="Weekly Gross GMV Trend (₹)",
            labels={"week_label": "Week", "gmv": "GMV (₹)", "day_part": "Window"},
        )
        st.plotly_chart(style_plotly(fig4), use_container_width=True)

    # Compact Business Questions Reference Table
    with st.expander("View Summary Table — All 12 Business Questions (Full Unfiltered Dataset)"):
        km = bundle["key_metrics"]
        q_rows = [
            ("Q1", "Delivered orders (16 weeks, cleaned)", f"{km['Q1']['delivered_orders_16w']:,}"),
            ("Q2", "Top city by Net GMV since launch", f"{km['Q2'][0]['city']} ({fmt_inr(km['Q2'][0]['net_gmv'])})"),
            ("Q3", "Night order share since launch", f"{km['Q3']['night_share_pct']:.2f}%"),
            ("Q4", "AOV since launch (Night / Day)", f"₹{km['Q4']['night_aov']:.2f} / ₹{km['Q4']['day_aov']:.2f}"),
            ("Q5", "On-time % since launch (Night / Day)", f"{km['Q5']['night_on_time_pct']:.2f}% / {km['Q5']['day_on_time_pct']:.2f}%"),
            ("Q6", "CM per order since launch (Night / Day)", f"₹{km['Q6']['night_cm_per_order']:.2f} / ₹{km['Q6']['day_cm_per_order']:.2f}"),
            ("Q7", "City with most negative night CM/order", f"{km['Q7']['worst_city']} (₹{km['Q7']['worst_city_cm_per_order']:.2f})"),
            ("Q8", "Night repeat rate", f"{km['Q8']['night_repeat_rate_pct']:.2f}%"),
            ("Q9", "Refund rate (Night / Day)", f"{km['Q9']['night_refund_rate_pct']:.2f}% / {km['Q9']['day_refund_rate_pct']:.2f}%"),
            ("Q10", "Duplicate order rows removed", f"{km['Q10']['total_duplicate_rows_removed']:,} ({km['Q10']['exact_duplicates']:,} exact + {km['Q10']['normalized_only_duplicates']:,} norm)"),
            ("Q11", "Raw rows stamped in UTC", f"{km['Q11']['utc_raw_rows']:,}"),
            ("Q12", "Experiment lift (orders/assigned user)", f"{km['Q12']['lift_pct']:+.2f}% ({km['Q12']['free_delivery_rate']:.4f} vs {km['Q12']['control_rate']:.4f})"),
        ]
        st.dataframe(pd.DataFrame(q_rows, columns=["Q", "Metric", "Result"]), hide_index=True, use_container_width=True)
