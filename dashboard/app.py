"""Zippto Night Owl — Enterprise Streamlit Analytics Dashboard."""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.components.data_service import (
    load_dashboard_bundle,
    render_global_filters,
)
from dashboard.pages import (
    p1_executive_overview,
    p2_data_quality,
    p3_unit_economics,
    p4_customer_analytics,
    p5_experiment_analytics,
    p6_demand_forecasting,
    p7_ask_the_data,
)

st.set_page_config(
    page_title="Zippto Night Owl | Late-Night Analytics",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Subtle clean enterprise CSS
st.markdown(
    """
    <style>
      .block-container { padding-top: 1.4rem; padding-bottom: 2rem; }
      section[data-testid="stSidebar"] { background-color: #FFFFFF; border-right: 1px solid #E2E8F0; }
      div[data-testid="stMetricValue"] { font-size: 1.45rem; }
      .verdict-box {
        background: linear-gradient(135deg, #FEF2F2 0%, #FFFFFF 100%);
        border: 1px solid #FECACA; border-left: 5px solid #DC2626;
        border-radius: 8px; padding: 14px 18px; margin: 12px 0 18px 0;
      }
      .info-box {
        background: #F1F5F9; border-left: 4px solid #1E3A5F;
        border-radius: 6px; padding: 12px 16px; margin: 10px 0;
      }
    </style>
    """,
    unsafe_allow_html=True,
)

bundle = load_dashboard_bundle()

# Sidebar brand & navigation
st.sidebar.markdown(
    """
    <div style="padding:4px 0 12px 0;border-bottom:1px solid #E2E8F0;margin-bottom:12px;">
      <div style="font-size:1.15rem;font-weight:800;color:#1E3A5F;letter-spacing:-0.01em;">
        ZIPPTO NIGHT OWL
      </div>
      <div style="font-size:0.78rem;color:#64748B;">
        Are Late-Night Orders Making or Losing Money?
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

PAGES = {
    "1. Executive Overview": p1_executive_overview.render,
    "2. Data Quality": p2_data_quality.render,
    "3. Unit Economics": p3_unit_economics.render,
    "4. Customer Analytics": p4_customer_analytics.render,
    "5. Experiment Analytics": p5_experiment_analytics.render,
    "6. Demand Forecasting": p6_demand_forecasting.render,
    "7. Ask the Data": p7_ask_the_data.render,
}

page_choice = st.sidebar.radio("Navigate", list(PAGES.keys()), label_visibility="collapsed")
st.sidebar.markdown("---")
filters = render_global_filters(bundle)
st.sidebar.markdown("---")
st.sidebar.caption(
    "Definitions: Night = 00:00–04:00 IST | Launch = 28 Sep 2026 | "
    "Data = 16 weeks (W01–W16), 316,981 cleaned delivered orders."
)

PAGES[page_choice](bundle, filters)
