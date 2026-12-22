"""Page 5: Randomized Experiment Analytics & Novelty Effect."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.components.data_service import kpi_card, style_plotly
from src.config import COLORS


def render(bundle: dict, filters: dict) -> None:
    st.title("Experiment Analytics — Free Delivery A/B Test")
    st.caption("Intent-to-treat (ITT) evaluation across all 42,000 assigned users (W09–W16, 8 post-launch weeks).")

    km = bundle["key_metrics"]
    q12 = km["Q12"]
    nov = km["novelty"]
    outcomes = bundle["exp_outcomes"]
    weekly = bundle["exp_weekly"]
    balance = bundle["exp_balance"]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.markdown(kpi_card("Free Delivery Users", f"{q12['n_free_delivery']:,}", "50.23% of total (SRM p=0.34)", "night"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Control Users", f"{q12['n_control']:,}", "49.77% of total", "neutral"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Pooled Order Lift", f"{q12['lift_pct']:+.2f}%", f"{q12['free_delivery_rate']:.4f} vs {q12['control_rate']:.4f}/user", "positive"), unsafe_allow_html=True)
    c4.markdown(kpi_card("Week 8 (L+8) Lift", f"{weekly.iloc[-1]['freq_lift_pct']:+.2f}%", "Novelty decayed to ZERO!", "negative"), unsafe_allow_html=True)
    cm_row = outcomes.loc[outcomes["metric"] == "Night CM (fully loaded) per assigned user (₹)"].iloc[0]
    c5.markdown(kpi_card("CM Impact / User", f"₹{cm_row['abs_diff']:+.2f}", f"₹{cm_row['free_delivery']:.2f} vs ₹{cm_row['control']:.2f}", "negative"), unsafe_allow_html=True)

    st.write("")
    st.markdown(
        f"""
        <div class="verdict-box">
          <strong style="color:#991B1B;">STATISTICAL SIGNIFICANCE ≠ COMMERCIAL SUCCESS:</strong>
          Free delivery produced a statistically significant <strong>+14.85%</strong> pooled lift in night orders/user (<em>p</em> &lt; 10⁻¹⁰) —
          <strong>but</strong> the lift decayed from <strong>+{nov['early_lift_pct_w1_w4']:.1f}%</strong> (L+1 to L+4) to
          <strong>+{nov['late_lift_pct_w5_w8']:.1f}%</strong> (L+5 to L+8), hitting <strong>−0.03% by Week 8</strong>.
          Meanwhile, it failed to raise unique night conversion (21.53% vs 21.18%, <em>p</em> = 0.377) or daytime orders
          (+0.95%, <em>p</em> = 0.275), while destroying <strong>₹12.48</strong> of <em>incremental variable CM</em> per assigned user
          (<strong>~₹2.63 L</strong> real cash impact over 8 weeks; allocated CM diff is −₹19.17/user because fixed store cost is constant).
          <strong>Recommendation: End free delivery.</strong>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Weekly novelty charts
    col1, col2 = st.columns(2)
    with col1:
        fig_l = px.bar(
            weekly, x="week_label", y="freq_lift_pct", text_auto=".1f",
            title="Weekly Night Order Frequency Lift: Free Delivery vs Control (%)",
            labels={"week_label": "Post-Launch Week", "freq_lift_pct": "Relative Lift (%)"},
            color=weekly["freq_lift_pct"].apply(lambda v: "Positive" if v >= 0 else "Negative"),
            color_discrete_map={"Positive": COLORS["accent"], "Negative": COLORS["negative"]},
        )
        fig_l.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig_l.update_layout(showlegend=False)
        st.plotly_chart(style_plotly(fig_l), use_container_width=True)

    with col2:
        fig_conv = go.Figure()
        fig_conv.add_trace(go.Scatter(x=weekly["week_label"], y=weekly["t_conv_pct"], mode="lines+markers", name="Free Delivery", line=dict(color=COLORS["night"], width=2.5)))
        fig_conv.add_trace(go.Scatter(x=weekly["week_label"], y=weekly["c_conv_pct"], mode="lines+markers", name="Control (₹25 fee)", line=dict(color=COLORS["neutral"], width=2.5)))
        fig_conv.update_layout(title="Weekly Night Conversion Rate (% of Assigned Users)", yaxis_title="Conversion (%)")
        st.plotly_chart(style_plotly(fig_conv), use_container_width=True)

    col3, col4 = st.columns(2)
    with col3:
        fig_cm = go.Figure()
        fig_cm.add_trace(go.Scatter(x=weekly["week_label"], y=weekly["t_cm_per_order"], mode="lines+markers", name="Free Delivery", line=dict(color=COLORS["negative"], width=2.5)))
        fig_cm.add_trace(go.Scatter(x=weekly["week_label"], y=weekly["c_cm_per_order"], mode="lines+markers", name="Control (₹25 fee)", line=dict(color=COLORS["day"], width=2.5)))
        fig_cm.add_hline(y=0, line_color="#0F172A", line_dash="dash")
        fig_cm.update_layout(title="Weekly Night CM per Order by Experiment Arm (₹)", yaxis_title="CM / Order (₹)")
        st.plotly_chart(style_plotly(fig_cm), use_container_width=True)

    with col4:
        fig_day = px.bar(
            weekly, x="week_label", y="day_freq_lift_pct", text_auto=".1f",
            title="Weekly Daytime Spillover Lift (% Orders / Assigned User)",
            labels={"week_label": "Post-Launch Week", "day_freq_lift_pct": "Daytime Lift (%)"},
            color_discrete_sequence=[COLORS["primary"]],
        )
        fig_day.add_hline(y=0, line_color="#0F172A", line_dash="dash")
        st.plotly_chart(style_plotly(fig_day), use_container_width=True)

    st.markdown("### Complete Experiment Outcome Table (with 95% CIs & BH-FDR Adjusted p-Values)")
    disp = outcomes.copy()
    for col in ["free_delivery", "control", "abs_diff", "rel_lift_pct", "ci_95_low", "ci_95_high"]:
        disp[col] = disp[col].map(lambda v: f"{v:,.4f}")
    disp["p_value"] = disp["p_value"].map(lambda v: f"{v:.2e}")
    disp["p_value_fdr"] = disp["p_value_fdr"].map(lambda v: f"{v:.2e}")
    st.dataframe(disp, hide_index=True, use_container_width=True)
    st.download_button("Export Experiment Outcomes CSV", outcomes.to_csv(index=False).encode("utf-8"), "zippto_experiment_outcomes.csv", "text/csv")

    with st.expander("Randomization Balance & Contamination Check (Baseline W01–W08)"):
        st.dataframe(balance.round(4), hide_index=True, use_container_width=True)
        st.caption(
            "SRM chi-square p = 0.3389; City distribution chi-square p = 0.4925. Account tenure shows SMD = −0.026 "
            "(negligible practical imbalance; p = 0.009 due to n = 42,000). "
            "Contamination audit: 0 control night orders got ₹0 fee; 0 free-delivery night orders paid ₹25; "
            "0 users switched groups; 0 daytime orders received free delivery (all 144,383 paid ₹15)."
        )

    # Bonus: City-level experiment breakdown
    if "city_exp" in bundle.get("bonus", {}):
        st.markdown("### City-Level Experiment Breakdown (Active City Filter)")
        ce = bundle["bonus"]["city_exp"]
        ce_f = ce.loc[ce["city"].isin(filters["cities"])]
        if len(ce_f):
            st.dataframe(ce_f, hide_index=True, use_container_width=True)
            st.download_button("Export City Experiment CSV", ce_f.to_csv(index=False).encode("utf-8"), "zippto_city_experiment.csv", "text/csv")
