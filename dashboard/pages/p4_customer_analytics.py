"""Page 4: Customer Analytics & Cohorts."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from dashboard.components.data_service import apply_filters, kpi_card, style_plotly
from src.config import COLORS


def render(bundle: dict, filters: dict) -> None:
    st.title("Customer Analytics & Cohorts")
    st.caption("Habit formation, repeat behavior, and night-vs-non-night daytime purchasing patterns.")

    df_all = apply_filters(bundle["cleaned"], filters)
    post_night = df_all.loc[df_all["since_launch"] & df_all["is_night"]]

    if len(post_night):
        cc = post_night.groupby("customer_id")["order_id"].count()
        n_cust = len(cc)
        n_rep = int((cc >= 2).sum())
        rep_rate = n_rep / n_cust * 100
        avg_freq = cc.mean()
    else:
        n_cust, n_rep, rep_rate, avg_freq = 0, 0, 0.0, 0.0

    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(kpi_card("Night Customers", f"{n_cust:,}", "≥1 night order (filtered)", "night"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Repeat Night Users", f"{n_rep:,}", "≥2 night orders", "positive"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Night Repeat Rate", f"{rep_rate:.2f}%", "Habit strength", "night"), unsafe_allow_html=True)
    c4.markdown(kpi_card("Avg Night Orders / User", f"{avg_freq:.2f}", "Among night converters", "neutral"), unsafe_allow_html=True)

    st.write("")
    col1, col2 = st.columns(2)
    with col1:
        if len(post_night):
            buckets = post_night.groupby("customer_id")["order_id"].count().clip(upper=6)
            b_df = buckets.value_counts().sort_index().reset_index()
            b_df.columns = ["Night Orders", "Customers"]
            b_df["Night Orders"] = b_df["Night Orders"].map(lambda x: "6+" if x == 6 else str(x))
            fig = px.bar(
                b_df, x="Night Orders", y="Customers", text_auto=",",
                title="Night Order Frequency Distribution (Per Customer)",
                color_discrete_sequence=[COLORS["night"]],
            )
            st.plotly_chart(style_plotly(fig), use_container_width=True)
        else:
            st.info("Select 'Night' to view night customer frequency.")

    with col2:
        city_cust = bundle["city_cust"]
        fig2 = px.bar(
            city_cust, x="city", y=["night_penetration_pct", "night_repeat_rate_pct"], barmode="group",
            title="City-Level Night Penetration & Repeat Rate (%) — Full Dataset",
            labels={"value": "%", "city": "City", "variable": "Metric"},
            color_discrete_map={"night_penetration_pct": COLORS["accent"], "night_repeat_rate_pct": COLORS["night"]},
        )
        st.plotly_chart(style_plotly(fig2), use_container_width=True)

    # Cohort comparison (observational)
    st.markdown("### Night vs Non-Night Customer Cohorts (Observational — NOT Causal)")
    st.dataframe(bundle["cohort_summary"].round(2), hide_index=True, use_container_width=True)
    st.download_button("Export Cohort Summary CSV", bundle["cohort_summary"].round(2).to_csv(index=False).encode("utf-8"), "zippto_cohort_summary.csv", "text/csv")

    cw = bundle["cohort_weekly"].sort_values("week_num")
    fig3 = px.line(
        cw, x="week_label", y="day_orders_per_cust", color="cohort", markers=True,
        title="Weekly Daytime Orders per Customer: Night vs Non-Night Cohorts (W01–W16)",
        labels={"week_label": "Week", "day_orders_per_cust": "Day Orders / Customer", "cohort": "Cohort"},
        color_discrete_map={"Night Customers": COLORS["night"], "Non-Night Customers": COLORS["neutral"]},
    )
    fig3.add_vline(x=7.5, line_dash="dash", line_color="#DC2626", annotation_text="Night Launch (W09)")
    st.plotly_chart(style_plotly(fig3), use_container_width=True)

    st.markdown(
        """
        <div class="info-box">
          <strong>Correlation vs Causation Check:</strong> Night customers and non-night customers have virtually identical
          daytime ordering rates (<strong>3.44</strong> vs <strong>3.44</strong> orders/customer post-launch) and identical daytime repeat rates
          (<strong>69.4%</strong> vs <strong>69.4%</strong>). Meanwhile, night customers generate <strong>₹70.64 lower</strong> total post-launch CM/customer
          (₹263.46 vs ₹334.10) because of night-order losses. Night delivery does <strong>not</strong> appear to create daytime halo growth.
        </div>
        """,
        unsafe_allow_html=True,
    )
