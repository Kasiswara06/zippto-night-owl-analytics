"""Page 6: Four-Week Night Demand Forecasting."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from dashboard.components.data_service import kpi_card, style_plotly
from src.config import COLORS
from src.forecasting import forecast_night_demand


def render(bundle: dict, filters: dict) -> None:
    st.title("Demand Forecasting — Next 4 Weeks (W17–W20)")
    st.caption("Chronological holdout validation (6 weeks train / 2 weeks val) with 80% & 95% prediction intervals.")

    city_scope = st.multiselect(
        "Forecast scope (Cities)", ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"],
        default=filters["cities"],
        key=f"fc_cities_{'_'.join(sorted(filters['cities']))}",
    )
    cleaned = bundle["cleaned"]
    if city_scope:
        cleaned = cleaned.loc[cleaned["city"].isin(city_scope)]
    if len(cleaned.loc[cleaned["since_launch"] & cleaned["is_night"]]) == 0:
        st.warning("Select at least one city with post-launch night orders to generate a forecast.")
        return

    fc_res = forecast_night_demand(cleaned, horizon=4)
    hist = fc_res["weekly_history"]
    fc = fc_res["forecast"]
    comp = fc_res["comparison"]
    val_det = fc_res["validation_detail"]

    c1, c2, c3, c4 = st.columns(4)
    c1.markdown(kpi_card("Winning Model", fc_res["best_model"], "Lowest holdout RMSE", "neutral"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Holdout RMSE", f"{comp.iloc[0]['RMSE']:.1f}", f"MAE: {comp.iloc[0]['MAE']:.1f} orders", "positive"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Projected 4-Wk Total", f"{fc['forecast_orders'].sum():,.0f}", f"~{fc['forecast_orders'].mean():,.0f} orders/wk", "night"), unsafe_allow_html=True)
    c4.markdown(kpi_card("Daily HW Check", f"{fc['daily_hw_weekly_sum'].sum():,.0f}", "7-day seasonal cross-check", "day"), unsafe_allow_html=True)

    st.write("")
    # Historical + Forecast with prediction bands
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=hist["week_label"], y=hist["night_orders"],
        mode="lines+markers", name="Historical Actuals (W09–W16)",
        line=dict(color=COLORS["primary"], width=3),
    ))
    # Connect last actual to first forecast
    x_fc = [hist["week_label"].iloc[-1]] + fc["week_label"].tolist()
    y_fc = [hist["night_orders"].iloc[-1]] + fc["forecast_orders"].tolist()

    fig.add_trace(go.Scatter(
        x=fc["week_label"].tolist() + fc["week_label"].tolist()[::-1],
        y=fc["upper_95"].tolist() + fc["lower_95"].tolist()[::-1],
        fill="toself", fillcolor="rgba(49, 46, 129, 0.12)",
        line=dict(color="rgba(255,255,255,0)"), name="95% Prediction Interval",
    ))
    fig.add_trace(go.Scatter(
        x=fc["week_label"].tolist() + fc["week_label"].tolist()[::-1],
        y=fc["upper_80"].tolist() + fc["lower_80"].tolist()[::-1],
        fill="toself", fillcolor="rgba(49, 46, 129, 0.24)",
        line=dict(color="rgba(255,255,255,0)"), name="80% Prediction Interval",
    ))
    fig.add_trace(go.Scatter(
        x=x_fc, y=y_fc, mode="lines+markers", name=f"Forecast ({fc_res['best_model']})",
        line=dict(color=COLORS["night"], width=3, dash="dash"),
    ))
    fig.update_layout(title="Weekly Night Demand: Actuals & 4-Week Forecast", yaxis_title="Night Orders")
    st.plotly_chart(style_plotly(fig, 400), use_container_width=True)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("### Model Accuracy Comparison (Holdout: W15–W16)")
        st.dataframe(comp.round(2), hide_index=True, use_container_width=True)
    with col2:
        st.markdown("### 4-Week Forecast Table (W17–W20)")
        st.dataframe(fc[["week_label", "forecast_orders", "lower_80", "upper_80", "lower_95", "upper_95", "daily_hw_weekly_sum"]], hide_index=True, use_container_width=True)
        st.download_button("Export 4-Week Forecast CSV", fc.to_csv(index=False).encode("utf-8"), "zippto_demand_forecast_4w.csv", "text/csv")

    with st.expander("Actual vs Predicted on Holdout Weeks (W15–W16)"):
        st.dataframe(val_det.round(1), hide_index=True, use_container_width=True)

    st.markdown("### Forecast Limitations")
    for lim in fc_res["limitations"]:
        st.markdown(f"- {lim}")
