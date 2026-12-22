"""Page 7: Ask the Data — AI-Powered Open-Ended Business Intelligence Assistant."""
from __future__ import annotations

import streamlit as st

from dashboard.components.data_service import kpi_card
from src.ask_the_data import EXAMPLE_CATEGORIES, ask_assistant
from src.nlq.llm_adapter import get_llm_status
from src.nlq.query_planner import ConversationContext


def _render_response(res, idx: int, expanded_default: bool = False) -> None:
    """Render a structured AssistantResponse cleanly."""
    # Status-aware banner
    if res.status == "ok" and res.answered:
        st.markdown(
            f"""
            <div style="background:#FFFFFF;border:1px solid #CBD5E1;border-left:5px solid #0EA5A4;
                        border-radius:8px;padding:14px 18px;margin-bottom:10px;">
              <div style="font-size:0.74rem;color:#64748B;text-transform:uppercase;letter-spacing:0.05em;font-weight:700;">
                Query: {res.question}
              </div>
              <div style="font-size:1.05rem;color:#0F172A;margin-top:6px;">{res.headline.replace('**', '')}</div>
              <div style="font-size:0.9rem;color:#334155;margin-top:6px;">{res.explanation.replace('**', '')}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif res.status == "ambiguous":
        st.warning(f"**{res.headline.replace('**', '')}** — {res.explanation}")
    elif res.status == "blocked":
        st.error(f"**{res.headline.replace('**', '')}** — {res.explanation}")
    elif res.status in {"missing_data", "unsupported", "no_data"}:
        st.info(f"**{res.headline.replace('**', '')}** — {res.explanation}")
    else:
        st.info(res.explanation)

    # KPI Cards
    if res.kpis:
        cols = st.columns(len(res.kpis))
        for c, k in zip(cols, res.kpis):
            c.markdown(kpi_card(k["label"], k["value"], "", "night" if "Night" in k["label"] else "neutral"), unsafe_allow_html=True)
        st.write("")

    # Suggested follow-up chips for ambiguous / missing-data answers
    if res.suggested_questions:
        st.caption("Suggested questions:")
        s_cols = st.columns(min(len(res.suggested_questions), 3))
        for si, sq in enumerate(res.suggested_questions[:3]):
            if s_cols[si].button(sq, key=f"sug_{idx}_{si}", use_container_width=True):
                st.session_state["nlq_pending_query"] = sq
                st.rerun()

    # Chart + Table side-by-side when both add value
    if res.chart is not None and res.table is not None:
        st.plotly_chart(res.chart, use_container_width=True, key=f"nlq_chart_{idx}")
        st.dataframe(res.table, hide_index=True, use_container_width=True)
    elif res.table is not None:
        st.dataframe(res.table, hide_index=True, use_container_width=True)

    # CSV Download
    if res.table is not None and len(res.table) > 0:
        csv_bytes = res.table.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="Download Result CSV",
            data=csv_bytes,
            file_name=f"zippto_nlq_{res.intent}_{idx}.csv",
            mime="text/csv",
            key=f"dl_{idx}",
        )

    # Filter & transparency disclosures
    st.caption(f"Applied filters: {res.applied_filters}")
    if res.plan.follow_up_used:
        st.caption("Follow-up context applied from your previous turn (explicit values always override context).")

    # Structured Senior-Analyst Brief (B-G) when relevant
    if getattr(res, "analyst_sections", None):
        with st.expander("Senior Analyst Brief (Why / How / Evidence / Recommendation / Limitations)", expanded=True):
            for sec_title, sec_body in res.analyst_sections.items():
                st.markdown(f"**{sec_title}:** {sec_body}")

    with st.expander("Methodology, Parsed Query Plan & PostgreSQL SQL", expanded=expanded_default):
        st.markdown(f"**Calculation methodology:** {res.methodology}")
        st.markdown(
            f"**Parsed query plan:** `intent={res.plan.intent}` | "
            f"`metrics={res.plan.metrics}` | `dimensions={res.plan.dimensions}` | "
            f"`day_part={res.plan.day_part}` | `time_scope={res.plan.time_scope}` | "
            f"`sort={res.plan.sort_by} ({res.plan.sort_dir})` | `limit={res.plan.limit}`"
        )
        st.code(res.sql_snippet, language="sql")


def render(bundle: dict, filters: dict) -> None:
    llm_stat = get_llm_status()
    st.title("Ask the Data")
    st.markdown(
        f"<div style='color:#475569;font-size:0.95rem;margin-top:-8px;margin-bottom:10px;'>"
        f"Ask any business question in plain English about Zippto's actual 16-week dataset — "
        f"orders, sales, unit economics, profitability scenarios, customer cohorts, SLA, or the A/B experiment. "
        f"<span style='display:inline-block;background:#E2E8F0;color:#0F172A;font-size:0.75rem;font-weight:700;"
        f"padding:2px 8px;border-radius:12px;margin-left:6px;'>{llm_stat['label']}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )

    # Session state initialization
    if "nlq_history" not in st.session_state:
        st.session_state["nlq_history"] = []
    if "nlq_context" not in st.session_state:
        st.session_state["nlq_context"] = ConversationContext()
    if "nlq_pending_query" not in st.session_state:
        st.session_state["nlq_pending_query"] = None
    if "nlq_last_query" not in st.session_state:
        st.session_state["nlq_last_query"] = None
    if "nlq_last_pre_context" not in st.session_state:
        st.session_state["nlq_last_pre_context"] = ConversationContext()
    if "nlq_last_filter_sig" not in st.session_state:
        st.session_state["nlq_last_filter_sig"] = None

    # Prompt controls
    with st.form("nlq_form", clear_on_submit=True):
        c_in, c_btn = st.columns([5, 1])
        user_input = c_in.text_input(
            "Ask a question:",
            placeholder="e.g., Compare Bengaluru and Mumbai AOV, or What happens if night store costs are reduced by 30%?",
            label_visibility="collapsed",
        )
        submitted = c_btn.form_submit_button("Ask", type="primary", use_container_width=True)

    opt_l, opt_m, opt_e, opt_r = st.columns([2.0, 2.0, 1.3, 0.9])
    use_filters = opt_l.checkbox(
        "Apply sidebar City & Date Range filters",
        value=True,
        key="nlq_use_sidebar_filters",
        help="When checked, sidebar City & Date Range filters are applied before metrics are calculated. When unchecked, the full dataset is used. Explicit cities/dates in a question still override sidebar filters (disclosed below).",
    )
    opt_m.caption(f"Context: `{st.session_state['nlq_context'].to_summary()}`")
    if opt_e.button("Explain numbers", use_container_width=True, disabled=not st.session_state["nlq_history"]):
        st.session_state["nlq_pending_query"] = "How did you calculate this?"
        st.rerun()
    if opt_r.button("Clear chat", use_container_width=True):
        st.session_state["nlq_history"] = []
        st.session_state["nlq_context"] = ConversationContext()
        st.session_state["nlq_pending_query"] = None
        st.session_state["nlq_last_query"] = None
        st.session_state["nlq_last_pre_context"] = ConversationContext()
        st.session_state["nlq_last_filter_sig"] = None
        st.rerun()

    # Build explicit active filter parameters & cache-busting signature
    eff_sidebar_cities = list(filters["cities"]) if use_filters else None
    eff_sidebar_dates = tuple(filters["date_range"]) if use_filters else None
    current_filter_sig = (
        bool(use_filters),
        tuple(sorted(eff_sidebar_cities)) if eff_sidebar_cities is not None else None,
        tuple(str(d) for d in eff_sidebar_dates) if eff_sidebar_dates is not None else None,
    )

    # Display live Active Query Context bar (always reflects current checkbox + sidebar state)
    full_min = bundle["cleaned"]["order_date"].min()
    full_max = bundle["cleaned"]["order_date"].max()
    if use_filters:
        ctx_badge = "<span style='background:#DCFCE7;color:#166534;padding:2px 8px;border-radius:10px;font-weight:700;font-size:0.75rem;'>APPLIED</span>"
        ctx_cities = ", ".join(eff_sidebar_cities) if eff_sidebar_cities else "All 4 cities"
        ctx_dates = f"{eff_sidebar_dates[0]} to {eff_sidebar_dates[1]}" if eff_sidebar_dates else f"{full_min} to {full_max}"
    else:
        ctx_badge = "<span style='background:#E2E8F0;color:#334155;padding:2px 8px;border-radius:10px;font-weight:700;font-size:0.75rem;'>IGNORED (FULL DATASET)</span>"
        ctx_cities = "All 4 cities (Bengaluru, Mumbai, Gurugram, Hyderabad)"
        ctx_dates = f"{full_min} to {full_max} (Full 16 weeks)"
    st.markdown(
        f"<div style='background:#F8FAFC;border:1px solid #CBD5E1;border-radius:6px;padding:8px 12px;"
        f"font-size:0.82rem;color:#1E293B;margin:4px 0 12px 0;'>"
        f"<strong>Active Query Context:</strong> Sidebar Filters {ctx_badge} &nbsp;|&nbsp; "
        f"<strong>Cities:</strong> {ctx_cities} &nbsp;|&nbsp; "
        f"<strong>Date Range:</strong> {ctx_dates}"
        f"</div>",
        unsafe_allow_html=True,
    )

    # Handle click from starter chips or form submit OR automatic re-execution when checkbox/sidebar changes
    active_query = None
    is_filter_rerun = False
    if st.session_state["nlq_pending_query"]:
        active_query = st.session_state["nlq_pending_query"]
        st.session_state["nlq_pending_query"] = None
    elif submitted:
        active_query = user_input
    elif (
        st.session_state["nlq_last_query"] is not None
        and st.session_state["nlq_last_filter_sig"] != current_filter_sig
    ):
        # Checkbox toggled or sidebar City/Date Range changed -> invalidate stale answer and recompute!
        active_query = st.session_state["nlq_last_query"]
        is_filter_rerun = True

    if active_query is not None:
        # Use pre-query context when re-running due to filter toggle so it never mis-fires as a new follow-up
        base_ctx = (
            st.session_state["nlq_last_pre_context"]
            if is_filter_rerun
            else st.session_state["nlq_context"]
        )
        with st.spinner("Analyzing Zippto dataset..."):
            res = ask_assistant(
                question=active_query,
                cleaned_orders=bundle["cleaned"],
                experiment_assignment=bundle["exp_assign"],
                dq_summary=bundle["dq_summary"],
                city_filter=eff_sidebar_cities,
                date_range=eff_sidebar_dates,
                context=base_ctx,
            )
            st.session_state["nlq_last_query"] = active_query
            st.session_state["nlq_last_pre_context"] = base_ctx
            st.session_state["nlq_last_filter_sig"] = current_filter_sig
            st.session_state["nlq_context"] = res.updated_context
            if is_filter_rerun and st.session_state["nlq_history"]:
                # Replace stale latest result cleanly instead of duplicating the same question
                st.session_state["nlq_history"][-1] = res
            else:
                st.session_state["nlq_history"].append(res)

    # Show latest answer prominently
    if st.session_state["nlq_history"]:
        st.markdown("### Answer")
        latest_idx = len(st.session_state["nlq_history"]) - 1
        _render_response(st.session_state["nlq_history"][latest_idx], latest_idx)

        # Previous turns in session history
        if len(st.session_state["nlq_history"]) > 1:
            st.markdown("---")
            with st.expander(f"Conversation History ({len(st.session_state['nlq_history']) - 1} earlier turn(s))", expanded=False):
                for idx in range(latest_idx - 1, -1, -1):
                    _render_response(st.session_state["nlq_history"][idx], idx)
                    if idx > 0:
                        st.markdown("---")
    else:
        st.markdown(
            "<div class='info-box'>"
            "<strong>Ask follow-up questions naturally!</strong> For example:<br/>"
            "1. <em>Which city has the highest night orders?</em> → "
            "2. <em>What about its profitability?</em> → "
            "3. <em>Compare it with Mumbai.</em>"
            "</div>",
            unsafe_allow_html=True,
        )

    # Categorized prompt explorer (inspiration — not a limit!)
    st.markdown("---")
    st.markdown("##### Example prompts for inspiration *(you can ask any question in your own words)*")
    tabs = st.tabs(list(EXAMPLE_CATEGORIES.keys()))
    for tab, (cat, qs) in zip(tabs, EXAMPLE_CATEGORIES.items()):
        with tab:
            cols = st.columns(2)
            for i, eq in enumerate(qs):
                if cols[i % 2].button(eq, key=f"cat_{cat}_{i}", use_container_width=True):
                    st.session_state["nlq_pending_query"] = eq
                    st.rerun()
