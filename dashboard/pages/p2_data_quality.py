"""Page 2: Data Quality & Cleaning Audit."""
from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.components.data_service import kpi_card, style_plotly
from src.config import COLORS


def render(bundle: dict, filters: dict) -> None:
    st.title("Data Quality & Cleaning Audit")
    st.caption("Global raw-to-cleaned reconciliation across 340,249 raw order rows (unaffected by analytical filters).")

    dq = dict(zip(bundle["dq_summary"]["metric"], bundle["dq_summary"]["value"]))
    audit = bundle["audit"]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.markdown(kpi_card("Raw Order Rows", f"{int(dq['raw_orders_rows']):,}", "Source: orders.csv", "neutral"), unsafe_allow_html=True)
    c2.markdown(kpi_card("Cleaned Delivered", f"{int(dq['cleaned_delivered_orders']):,}", f"Diff = {int(dq['reconciliation_check_diff'])}", "positive"), unsafe_allow_html=True)
    c3.markdown(kpi_card("Duplicates Removed", f"{int(dq['total_duplicate_rows_removed']):,}", f"{int(dq['exact_duplicates_raw']):,} exact + {int(dq['normalized_only_duplicates_removed']):,} hidden", "negative"), unsafe_allow_html=True)
    c4.markdown(kpi_card("UTC Rows Normalized", f"{int(dq['utc_rows_in_raw']):,}", "legacy_pos ('Z') → IST", "night"), unsafe_allow_html=True)
    c5.markdown(kpi_card("Test Orders Removed", f"{int(dq['test_orders_removed_after_dedup']):,}", f"{int(dq['refund_rows_separated']):,} refunds linked", "day"), unsafe_allow_html=True)

    st.write("")
    st.markdown("### Before-and-After Cleaning Audit")
    st.dataframe(audit, hide_index=True, use_container_width=True)

    col_l, col_r = st.columns(2)
    with col_l:
        # Row reconciliation funnel / waterfall
        steps = [
            ("Raw Orders", int(dq["raw_orders_rows"]), "absolute"),
            ("Duplicates", -int(dq["total_duplicate_rows_removed"]), "relative"),
            ("Test / QA", -int(dq["test_orders_removed_after_dedup"]), "relative"),
            ("Refund Rows", -int(dq["refund_rows_separated"]), "relative"),
            ("Cancelled", -int(dq["cancelled_orders_excluded"]), "relative"),
            ("Cleaned Delivered", int(dq["cleaned_delivered_orders"]), "total"),
        ]
        fig = go.Figure(go.Waterfall(
            x=[s[0] for s in steps],
            y=[s[1] for s in steps],
            measure=[s[2] for s in steps],
            text=[f"{abs(s[1]):,}" for s in steps],
            textposition="outside",
            decreasing={"marker": {"color": COLORS["negative"]}},
            totals={"marker": {"color": COLORS["positive"]}},
            connector={"line": {"color": "#CBD5E1"}},
        ))
        fig.update_layout(title="Raw-to-Cleaned Row Reconciliation", yaxis_title="Rows")
        st.plotly_chart(style_plotly(fig), use_container_width=True)

    with col_r:
        # City spelling variants found in raw data
        cleaned = bundle["cleaned"]
        city_var = cleaned.groupby(["city", "city_raw"], as_index=False)["order_id"].count()
        city_var.columns = ["Canonical City", "Raw Spelling", "Cleaned Orders"]
        fig2 = px.bar(
            city_var.sort_values("Cleaned Orders", ascending=True),
            x="Cleaned Orders", y="Raw Spelling", color="Canonical City", orientation="h",
            title="13 Raw City Spellings → 4 Canonical Cities",
            color_discrete_sequence=[COLORS["primary"], COLORS["accent"], COLORS["night"], COLORS["day"]],
        )
        st.plotly_chart(style_plotly(fig2), use_container_width=True)

    st.markdown(
        f"""
        <div class="info-box">
          <strong>Key Data Engineering Findings Verified:</strong><br/>
          • <strong>Hidden duplicates:</strong> A naive full-row <code>drop_duplicates()</code> removes only {int(dq['exact_duplicates_raw']):,} rows; normalizing city &amp; UTC→IST first reveals all <strong>{int(dq['total_duplicate_rows_removed']):,}</strong> duplicate order IDs (0 business-field conflicts).<br/>
          • <strong>Refund linking:</strong> All <strong>{int(dq['refund_rows_separated']):,}</strong> refund rows append <code>-R</code> to the original <code>order_id</code> and are logged ~6 hours later (<strong>{int(dq['refunds_crossing_night_day_boundary']):,}</strong> cross the night/day boundary).<br/>
          • <strong>Store-night ledger:</strong> Complete 16 × 56 = <strong>{int(dq['store_nights_total']):,}</strong> store-nights (zero-order nights: <strong>{int(dq['store_nights_zero_orders'])}</strong>).<br/>
          • <strong>Referential integrity:</strong> 0 orphan customer, store, rider, or experiment IDs after removing QA test orders (<code>C_TEST_QA</code>).
        </div>
        """,
        unsafe_allow_html=True,
    )
