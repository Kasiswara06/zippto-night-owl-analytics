"""Cached data loading, unified filtering, and formatting utilities for Streamlit dashboard."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import CANONICAL_CITIES, COLORS, HOUR_BANDS, PROCESSED_DIR, RAW_DIR


def _load_fast(stem: str) -> pd.DataFrame:
    """Prefer compact Parquet (19.6 MB vs 117 MB CSV) with CSV fallback."""
    pq = PROCESSED_DIR / f"{stem}.parquet"
    if pq.exists():
        return pd.read_parquet(pq)
    return pd.read_csv(PROCESSED_DIR / f"{stem}.csv", low_memory=False)


@st.cache_data(show_spinner=False)
def load_dashboard_bundle() -> dict[str, Any]:
    """Load all processed datasets once and cache in memory (Parquet-accelerated)."""
    cleaned = _load_fast("cleaned_orders")
    cleaned["created_at_ist"] = pd.to_datetime(cleaned["created_at_ist"])
    cleaned["order_date"] = pd.to_datetime(cleaned["order_date"]).dt.date

    all_statuses = _load_fast("cleaned_all_statuses")
    all_statuses["order_date"] = pd.to_datetime(all_statuses["order_date"]).dt.date

    refunds = _load_fast("refunds")
    ledger = pd.read_csv(PROCESSED_DIR / "store_night_ledger.csv")
    ledger["order_date"] = pd.to_datetime(ledger["order_date"]).dt.date

    audit = pd.read_csv(PROCESSED_DIR / "cleaning_audit.csv")
    dq_summary = pd.read_csv(PROCESSED_DIR / "data_quality_summary.csv")
    exp_assign = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    exp_outcomes = pd.read_csv(PROCESSED_DIR / "exp_outcomes.csv")
    exp_weekly = pd.read_csv(PROCESSED_DIR / "exp_weekly_novelty.csv")
    exp_balance = pd.read_csv(PROCESSED_DIR / "exp_balance.csv")
    cohort_summary = pd.read_csv(PROCESSED_DIR / "cohort_summary.csv")
    cohort_weekly = pd.read_csv(PROCESSED_DIR / "cohort_weekly_day.csv")
    city_cust = pd.read_csv(PROCESSED_DIR / "city_customer_summary.csv")
    fc_4w = pd.read_csv(PROCESSED_DIR / "forecast_4w.csv")
    fc_comp = pd.read_csv(PROCESSED_DIR / "forecast_model_comparison.csv")
    fc_val = pd.read_csv(PROCESSED_DIR / "forecast_validation_detail.csv")
    with open(PROCESSED_DIR / "key_metrics.json", "r", encoding="utf-8") as f:
        key_metrics = json.load(f)

    return {
        "cleaned": cleaned,
        "all_statuses": all_statuses,
        "refunds": refunds,
        "ledger": ledger,
        "audit": audit,
        "dq_summary": dq_summary,
        "exp_assign": exp_assign,
        "exp_outcomes": exp_outcomes,
        "exp_weekly": exp_weekly,
        "exp_balance": exp_balance,
        "cohort_summary": cohort_summary,
        "cohort_weekly": cohort_weekly,
        "city_cust": city_cust,
        "fc_4w": fc_4w,
        "fc_comp": fc_comp,
        "fc_val": fc_val,
        "key_metrics": key_metrics,
    }


def render_global_filters(bundle: dict[str, Any]) -> dict[str, Any]:
    """Render consistent mandatory sidebar filters across all dashboard pages."""
    df = bundle["cleaned"]
    min_date, max_date = df["order_date"].min(), df["order_date"].max()
    all_weeks = sorted(df["week_label"].unique().tolist())
    all_bands = [label for _, _, label in HOUR_BANDS]

    st.sidebar.markdown("### Filters")
    cities = st.sidebar.multiselect("City", CANONICAL_CITIES, default=CANONICAL_CITIES)
    date_range = st.sidebar.date_input(
        "Date range (IST)",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    weeks = st.sidebar.multiselect("Week (W01–W16)", all_weeks, default=all_weeks)
    hour_bands = st.sidebar.multiselect("Hour band (IST)", all_bands, default=all_bands)
    day_parts = st.sidebar.multiselect("Day / Night", ["Night", "Day"], default=["Night", "Day"])
    exp_groups = st.sidebar.multiselect(
        "Experiment group",
        ["free_delivery", "control"],
        default=["free_delivery", "control"],
    )
    statuses = st.sidebar.multiselect(
        "Order status (view)",
        ["DELIVERED", "CANCELLED"],
        default=["DELIVERED"],
        help="Core financial & business KPIs always use DELIVERED orders.",
    )
    return {
        "cities": cities or CANONICAL_CITIES,
        "date_range": date_range if isinstance(date_range, tuple) and len(date_range) == 2 else (min_date, max_date),
        "weeks": weeks or all_weeks,
        "hour_bands": hour_bands or all_bands,
        "day_parts": day_parts or ["Night", "Day"],
        "exp_groups": exp_groups or ["free_delivery", "control"],
        "statuses": statuses or ["DELIVERED"],
    }


def apply_filters(df: pd.DataFrame, f: dict[str, Any], apply_status: bool = False) -> pd.DataFrame:
    """Apply unified sidebar filters to a dataframe."""
    mask = (
        df["city"].isin(f["cities"])
        & (df["order_date"] >= f["date_range"][0])
        & (df["order_date"] <= f["date_range"][1])
        & df["week_label"].isin(f["weeks"])
        & df["hour_band"].isin(f["hour_bands"])
        & df["day_part"].isin(f["day_parts"])
        & df["experiment_group"].isin(f["exp_groups"])
    )
    if apply_status and "status" in df.columns:
        mask = mask & df["status"].isin(f["statuses"])
    return df.loc[mask].copy()


def fmt_inr(val: float, decimals: int = 0) -> str:
    """Format number as INR with sign before symbol."""
    if pd.isna(val):
        return "—"
    sign = "-" if val < 0 else ""
    v = abs(val)
    if v >= 1e7:
        return f"{sign}₹{v/1e7:.2f} Cr"
    if v >= 1e5 and decimals == 0:
        return f"{sign}₹{v/1e5:.2f} L"
    return f"{sign}₹{v:,.{decimals}f}"


def kpi_card(label: str, value: str, delta: str = "", tone: str = "neutral") -> str:
    """Render a crisp enterprise KPI card in HTML."""
    border_map = {
        "positive": COLORS["positive"],
        "negative": COLORS["negative"],
        "night": COLORS["night"],
        "day": COLORS["day"],
        "neutral": COLORS["primary"],
    }
    delta_color = {
        "positive": COLORS["positive"],
        "negative": COLORS["negative"],
        "neutral": "#64748B",
        "night": COLORS["night"],
        "day": COLORS["day"],
    }.get(tone, "#64748B")
    border = border_map.get(tone, COLORS["primary"])
    delta_html = f'<div style="font-size:0.78rem;color:{delta_color};margin-top:4px;font-weight:600;">{delta}</div>' if delta else ""
    return f"""
    <div style="background:#FFFFFF;border:1px solid #E2E8F0;border-left:4px solid {border};
                border-radius:8px;padding:14px 16px;box-shadow:0 1px 2px rgba(15,23,42,0.04);height:100%;">
      <div style="font-size:0.75rem;color:#64748B;text-transform:uppercase;letter-spacing:0.04em;font-weight:600;">{label}</div>
      <div style="font-size:1.45rem;color:#0F172A;font-weight:700;margin-top:4px;line-height:1.15;">{value}</div>
      {delta_html}
    </div>
    """


def style_plotly(fig, height: int = 360):
    """Apply uniform clean executive styling to Plotly figures."""
    fig.update_layout(
        height=height,
        template="plotly_white",
        font=dict(family="Inter, Segoe UI, sans-serif", color="#1E293B", size=12),
        margin=dict(l=40, r=24, t=44, b=40),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0),
        hoverlabel=dict(bgcolor="#0F172A", font_color="#FFFFFF"),
    )
    return fig
