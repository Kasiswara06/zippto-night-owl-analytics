"""Automatic Plotly visualization engine driven by QueryPlan and result structure."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go

from src.config import COLORS
from src.nlq.metric_catalog import DIMENSION_CATALOG, METRIC_CATALOG
from src.nlq.query_executor import ExecutionResult


def _style(fig, height: int = 360):
    fig.update_layout(
        height=height,
        template="plotly_white",
        font=dict(family="Inter, Segoe UI, sans-serif", color="#1E293B", size=12),
        margin=dict(l=40, r=24, t=46, b=40),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0),
        hoverlabel=dict(bgcolor="#0F172A", font_color="#FFFFFF"),
    )
    return fig


def build_auto_chart(exec_res: ExecutionResult):
    """Select and return an appropriate Plotly Figure, or None if a chart adds no value."""
    plan = exec_res.plan
    tbl = exec_res.table
    meta = exec_res.metadata
    if plan.status != "ok" or tbl is None or len(tbl) == 0:
        return None

    # Special handlers
    if plan.special_handler == "why_night_loses" and "waterfall" in meta:
        wf = meta["waterfall"]
        fig = go.Figure(go.Waterfall(
            x=wf["step"].tolist(),
            y=wf["per_order_inr"].round(2).tolist(),
            measure=wf["measure"].tolist(),
            text=[f"₹{v:.2f}" for v in wf["per_order_inr"]],
            textposition="outside",
            increasing={"marker": {"color": COLORS["positive"]}},
            decreasing={"marker": {"color": COLORS["negative"]}},
            totals={"marker": {"color": COLORS["primary"]}},
        ))
        fig.update_layout(title="Per-Order Night Contribution Margin Bridge (₹)", yaxis_title="₹ / Order")
        return _style(fig, 380)

    if plan.special_handler == "what_if_store_cost":
        fig = go.Figure()
        fig.add_trace(go.Bar(x=tbl["city"], y=tbl["current_cm_per_ord"], name="Current CM/Ord", marker_color=COLORS["negative"]))
        fig.add_trace(go.Bar(x=tbl["city"], y=tbl["new_cm_per_ord"], name=f"Scenario (−{meta['reduction_pct']:.0f}% Store Cost)", marker_color=COLORS["positive"]))
        fig.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig.update_layout(barmode="group", title="City Night CM/Order: Current vs Scenario (₹)", yaxis_title="₹ / Order")
        return _style(fig)

    if plan.special_handler == "experiment":
        fig = go.Figure()
        fig.add_trace(go.Bar(x=tbl["experiment_group"], y=tbl["orders_per_user"], name="Orders / Assigned User", marker_color=COLORS["night"], text=tbl["orders_per_user"], textposition="outside"))
        fig.update_layout(title="Experiment: Night Orders per Assigned User (ITT)", yaxis_title="Orders / User")
        return _style(fig, 330)

    if plan.special_handler == "novelty":
        fig = px.bar(
            tbl, x="week_label", y="lift_pct", text_auto=".1f",
            title="Weekly Free-Delivery Lift Decay (%)",
            labels={"week_label": "Week", "lift_pct": "Relative Lift (%)"},
            color=tbl["lift_pct"].apply(lambda v: "Positive" if v >= 0 else "Negative"),
            color_discrete_map={"Positive": COLORS["accent"], "Negative": COLORS["negative"]},
        )
        fig.add_hline(y=0, line_color="#0F172A")
        fig.update_layout(showlegend=False)
        return _style(fig)

    if plan.special_handler == "forecast" and "forecast_obj" in meta:
        fc = meta["forecast_obj"]
        hist, fdf = fc["weekly_history"], fc["forecast"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=hist["week_label"], y=hist["night_orders"], mode="lines+markers", name="Actuals", line=dict(color=COLORS["primary"], width=2.5)))
        fig.add_trace(go.Scatter(
            x=fdf["week_label"].tolist() + fdf["week_label"].tolist()[::-1],
            y=fdf["upper_95"].tolist() + fdf["lower_95"].tolist()[::-1],
            fill="toself", fillcolor="rgba(49, 46, 129, 0.14)", line=dict(color="rgba(0,0,0,0)"), name="95% PI",
        ))
        fig.add_trace(go.Scatter(
            x=[hist["week_label"].iloc[-1]] + fdf["week_label"].tolist(),
            y=[hist["night_orders"].iloc[-1]] + fdf["forecast_orders"].tolist(),
            mode="lines+markers", name="Forecast", line=dict(color=COLORS["night"], width=2.5, dash="dash"),
        ))
        fig.update_layout(title=f"4-Week Night Demand Forecast ({fc['best_model']})", yaxis_title="Night Orders")
        return _style(fig)

    if plan.special_handler == "repeat_overview":
        fig = px.bar(tbl, x="orders_bucket", y="customers", text_auto=",", title="Customer Order Frequency Distribution", color_discrete_sequence=[COLORS["night"]])
        return _style(fig, 330)

    if plan.special_handler == "night_day_cohorts":
        fig = px.bar(tbl, x="cohort", y="day_orders_per_active_cust", text_auto=".2f", color="cohort", title="Daytime Orders per Active Customer by Cohort", color_discrete_map={"Night Customers": COLORS["night"], "Non-Night Customers": COLORS["neutral"]})
        fig.update_layout(showlegend=False)
        return _style(fig, 330)

    if plan.special_handler == "first_vs_last_4w":
        pm = plan.metrics[0]
        fig = px.bar(tbl, x="period_slice", y=pm, text_auto=",.2f", color="period_slice", title=f"{METRIC_CATALOG[pm].label}: First 4 Weeks vs Last 4 Weeks", color_discrete_sequence=[COLORS["primary"], COLORS["accent"]])
        fig.update_layout(showlegend=False)
        return _style(fig, 330)

    if plan.special_handler == "weekly_growth":
        pm = meta["metric_key"]
        fig = px.bar(
            tbl, x="week", y="wow_growth_pct", text_auto="+.1f",
            color=tbl["wow_growth_pct"].fillna(0).apply(lambda v: "Up" if v >= 0 else "Down"),
            color_discrete_map={"Up": COLORS["positive"], "Down": COLORS["negative"]},
            title=f"Week-over-Week Growth (%) — {METRIC_CATALOG[pm].label}",
            labels={"week": "Week", "wow_growth_pct": "WoW Growth (%)"},
        )
        fig.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig.update_layout(showlegend=False)
        return _style(fig)

    if plan.special_handler == "repeat_trend":
        fig = px.line(
            tbl, x="week", y="repeat_customers", markers=True,
            title="Weekly Repeat Customers Trend (≥2 Orders in Week)",
            labels={"week": "Week", "repeat_customers": "Repeat Customers"},
            color_discrete_sequence=[COLORS["night"]],
        )
        return _style(fig)

    if plan.special_handler == "night_order_share":
        fig = px.pie(
            tbl, names="day_part", values="orders", hole=0.45,
            title="Post-Launch Order Share: Night vs Day",
            color="day_part",
            color_discrete_map={"Night (00–04 IST)": COLORS["night"], "Day (04–24 IST)": COLORS["day"]},
        )
        return _style(fig, 340)

    if plan.special_handler == "customer_segments":
        fig = px.bar(
            tbl, x="segment", y="total_cm", text_auto=",.0f",
            color=tbl["total_cm"].apply(lambda v: "Profit" if v >= 0 else "Loss"),
            color_discrete_map={"Profit": COLORS["positive"], "Loss": COLORS["negative"]},
            title="Total Contribution Margin by Customer Frequency Segment (₹)",
            labels={"segment": "Customer Segment", "total_cm": "Total CM (₹)"},
        )
        fig.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig.update_layout(showlegend=False)
        return _style(fig)

    if plan.special_handler == "cm_decline_drivers" and not meta.get("single_week"):
        d_tbl = tbl.loc[tbl["driver"] != "TOTAL CM / ORDER"]
        fig = px.bar(
            d_tbl, x="driver", y="cm_impact_inr_ord", text_auto="+.2f",
            color=d_tbl["cm_impact_inr_ord"].apply(lambda v: "Positive" if v >= 0 else "Negative"),
            color_discrete_map={"Positive": COLORS["positive"], "Negative": COLORS["negative"]},
            title=f"CM/Order Change Attribution ({meta['early_label']} → {meta['late_label']})",
            labels={"driver": "Component", "cm_impact_inr_ord": "Impact (₹ / Order)"},
        )
        fig.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig.update_layout(showlegend=False)
        return _style(fig)

    if plan.special_handler == "discount_vs_profit" and "scatter_df" in meta:
        samp = meta["scatter_df"]
        fig = px.scatter(
            samp, x="discount", y="contribution_margin", color="day_part", opacity=0.55,
            color_discrete_map={"Night": COLORS["night"], "Day": COLORS["day"]},
            title=f"Discount vs Contribution Margin per Order (r = {meta['pearson_r']:.3f}, sample n={len(samp):,})",
            labels={"discount": "Discount (₹)", "contribution_margin": "Contribution Margin (₹)", "day_part": "Window"},
        )
        fig.add_hline(y=0, line_dash="dash", line_color=COLORS["negative"])
        return _style(fig, 380)

    if plan.special_handler == "what_if_rider_cost":
        fig = go.Figure()
        fig.add_trace(go.Bar(x=tbl["day_part"], y=tbl["current_cm_per_ord"], name="Current CM/Ord", marker_color=COLORS["primary"]))
        fig.add_trace(go.Bar(x=tbl["day_part"], y=tbl["new_cm_per_ord"], name=f"Scenario ({meta['rider_change_pct']:+.0f}% Rider Cost)", marker_color=COLORS["negative"] if meta["rider_change_pct"] > 0 else COLORS["positive"]))
        fig.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig.update_layout(barmode="group", title="CM per Order: Current vs Rider Cost Scenario (₹)", yaxis_title="₹ / Order")
        return _style(fig, 340)

    if plan.special_handler == "before_after_launch":
        fig = go.Figure()
        fig.add_trace(go.Bar(x=tbl["period"], y=tbl["orders"], name="Delivered Orders", marker_color=COLORS["accent"], text=tbl["orders"], textposition="outside"))
        fig.update_layout(title="Before vs After Launch: Delivered Orders", yaxis_title="Orders")
        return _style(fig, 340)

    if plan.special_handler in {"data_quality", "explain_previous", "business_recommendation", "schema_discovery"} or meta.get("scalar") or len(plan.dimensions) == 0:
        return None

    # Dynamic chart selection based on primary dimension & metric
    if len(tbl) < 2:
        return None

    dim0 = plan.dimensions[0]
    pm = plan.metrics[0]
    mdef = METRIC_CATALOG[pm]
    ddef = DIMENSION_CATALOG[dim0]

    # Time series -> line chart
    if dim0 in {"week", "month"}:
        fig = px.line(
            tbl, x=dim0, y=pm, markers=True,
            title=f"{mdef.label} by {ddef.label}",
            labels={dim0: ddef.label, pm: mdef.label},
            color=plan.dimensions[1] if len(plan.dimensions) > 1 else None,
        )
        if mdef.is_profitability:
            fig.add_hline(y=0, line_dash="dash", line_color=COLORS["negative"])
        return _style(fig)

    # Diverging profitability bar chart when metric can be negative
    if mdef.is_profitability and (tbl[pm] < 0).any():
        fig = px.bar(
            tbl, x=dim0, y=pm, text_auto=".2f",
            color=tbl[pm].apply(lambda v: "Profit" if v >= 0 else "Loss"),
            color_discrete_map={"Profit": COLORS["positive"], "Loss": COLORS["negative"]},
            title=f"{mdef.label} by {ddef.label}",
            labels={dim0: ddef.label, pm: mdef.label},
        )
        fig.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig.update_layout(showlegend=False)
        if dim0 == "hour":
            fig.update_xaxes(dtick=1)
        return _style(fig)

    # Default clean bar chart
    color_col = plan.dimensions[1] if len(plan.dimensions) > 1 else None
    fig = px.bar(
        tbl, x=dim0, y=pm, color=color_col, barmode="group" if color_col else "relative",
        text_auto=",.1f" if mdef.fmt in {"float2", "pct", "inr2"} else ",.0f",
        title=f"{mdef.label} by {ddef.label}",
        labels={dim0: ddef.label, pm: mdef.label},
        color_discrete_sequence=[COLORS["night"], COLORS["day"], COLORS["accent"], COLORS["primary"]],
    )
    if dim0 == "hour":
        fig.update_xaxes(dtick=1)
    return _style(fig)
