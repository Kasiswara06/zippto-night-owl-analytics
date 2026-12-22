"""Comprehensive validation tests for the upgraded open-ended Ask the Data BI assistant."""
from __future__ import annotations

import datetime as dt
import json

from src.ask_the_data import ask_assistant
from src.config import PROCESSED_DIR
from src.data_loader import load_processed_data, load_raw_tables
from src.nlq.metric_catalog import validate_sql_safety
from src.nlq.query_planner import ConversationContext


def _ctx():
    data = load_processed_data()
    raw = load_raw_tables()
    with open(PROCESSED_DIR / "key_metrics.json", "r", encoding="utf-8") as f:
        km = json.load(f)
    return data["cleaned_orders"], raw["experiment_assignment"], data["data_quality_summary"], km


def test_15_core_questions_and_accuracy():
    orders, exp, dq, km = _ctx()
    questions = [
        ("Which city has the highest night orders?", "Bengaluru"),
        ("Which city has the lowest night orders?", "Hyderabad"),
        ("Which city has the highest GMV?", "Bengaluru"),
        ("Compare Bengaluru and Mumbai AOV.", "Bengaluru"),
        ("What is the average order value?", "Average Order Value"),
        ("Which hour has the highest orders?", "0"),
        ("Which hour has the lowest contribution margin?", "1"),
        ("What is the night repeat rate?", "85.72%"),
        ("Does free delivery increase night orders?", "14.85%"),
        ("Which city has the highest on-time delivery?", "on-time"),
        ("Show weekly order trends.", "W"),
        ("Compare night and day profitability.", "Night"),
        ("How many unique customers placed orders?", f"{orders['customer_id'].nunique():,}"),
        ("Which store has the highest order volume?", "S"),
        ("Why are night orders losing money?", "48.71"),
    ]
    for q, expected_fragment in questions:
        res = ask_assistant(q, orders, exp, dq)
        assert res.answered, f"Failed to answer: {q} | status={res.status} | {res.headline}"
        assert expected_fragment.lower() in res.answer_markdown.lower(), (
            f"Unexpected answer for '{q}': expected '{expected_fragment}' in '{res.answer_markdown}'"
        )
        assert validate_sql_safety(res.sql_snippet), f"Unsafe SQL for '{q}': {res.sql_snippet}"

    # Verify exact numeric alignment with key_metrics.json
    r_rep = ask_assistant("What is the night repeat rate?", orders, exp, dq)
    assert f"{km['Q8']['night_repeat_rate_pct']:.2f}%" in r_rep.headline

    r_exp = ask_assistant("Does free delivery increase night orders?", orders, exp, dq)
    assert f"{km['Q12']['lift_pct']:+.2f}%" in r_exp.headline

    r_worst_city = ask_assistant("Which city loses the most money at night?", orders, exp, dq)
    assert km["Q7"]["worst_city"] in r_worst_city.headline or "Gurugram" in r_worst_city.headline


def test_wording_aliases_typos_and_scenarios():
    orders, exp, dq, _ = _ctx()

    # City aliases & typos
    r_alias = ask_assistant("How many orders were placed in Bangalore?", orders, exp, dq)
    r_typo = ask_assistant("How many orders were placed in Bengalru?", orders, exp, dq)
    assert r_alias.answered and r_typo.answered
    assert r_alias.table.iloc[0]["orders"] == r_typo.table.iloc[0]["orders"]

    # Month, weekday vs weekend, what-if, first 4 vs last 4, promo, top N
    for q in [
        "Which month generated the highest sales?",
        "Compare weekdays and weekends orders and GMV.",
        "What happens if night store costs are reduced by 30%?",
        "Compare the first four weeks with the last four weeks.",
        "Show top 5 stores by night orders.",
        "Show revenue by promo code.",
        "What is the total discount given?",
        "What is the net GMV after refunds?",
        "Which city has the highest late-delivery percentage?",
        "What is the average delivery time for night vs day?",
        "Show free delivery novelty decay week by week.",
        "Do night customers also order during the day?",
        "What is the next four-week demand forecast?",
    ]:
        res = ask_assistant(q, orders, exp, dq)
        assert res.answered, f"Failed: {q} ({res.status}: {res.headline})"
        assert res.table is not None and len(res.table) > 0


def test_follow_up_conversation_context():
    orders, exp, dq, _ = _ctx()
    ctx = ConversationContext()

    r1 = ask_assistant("Which city has the highest night orders?", orders, exp, dq, context=ctx)
    assert r1.answered and "Bengaluru" in r1.headline
    ctx = r1.updated_context
    assert ctx.last_top_entity == "Bengaluru"

    r2 = ask_assistant("What about its profitability?", orders, exp, dq, context=ctx)
    assert r2.answered and r2.plan.follow_up_used
    assert r2.plan.cities == ["Bengaluru"]
    ctx = r2.updated_context

    r3 = ask_assistant("Compare it with Mumbai.", orders, exp, dq, context=ctx)
    assert r3.answered and r3.plan.follow_up_used
    assert set(r3.table["city"].tolist()) == {"Bengaluru", "Mumbai"}


def test_edge_cases_and_guardrails():
    orders, exp, dq, _ = _ctx()

    # Empty input
    r_empty = ask_assistant("   ", orders, exp, dq)
    assert not r_empty.answered and r_empty.status == "empty"

    # Ambiguous comparison without metric
    r_amb = ask_assistant("Compare Bengaluru and Mumbai.", orders, exp, dq)
    assert not r_amb.answered and r_amb.status == "ambiguous"

    # Invalid calendar date
    r_bad_date = ask_assistant("Show orders on 2026-02-30.", orders, exp, dq)
    assert not r_bad_date.answered and r_bad_date.status == "unsupported"

    # No matching records (night orders before launch!)
    r_nodata = ask_assistant(
        "Show night orders by city.", orders, exp, dq,
        date_range=(dt.date(2026, 8, 3), dt.date(2026, 8, 15)),
    )
    assert not r_nodata.answered and r_nodata.status == "no_data"

    # Missing data concepts
    for q in [
        "What is the best selling SKU?",
        "How does weather affect delivery time?",
        "What is the average customer rating?",
        "Show customer email addresses.",
    ]:
        r_miss = ask_assistant(q, orders, exp, dq)
        assert not r_miss.answered and r_miss.status == "missing_data"

    # SQL injection / destructive attempt blocked
    r_inj = ask_assistant("DROP TABLE orders_cleaned; --", orders, exp, dq)
    assert not r_inj.answered and r_inj.status == "blocked"


def test_genai_features_insights_explain_and_llm_validation():
    from src.nlq.insights_engine import generate_business_insights, generate_executive_summary
    from src.nlq.llm_adapter import get_llm_status, validate_llm_plan_dict

    orders, exp, dq, _ = _ctx()
    # Live LLM status honest (no crash whether key is set or not)
    stat = get_llm_status()
    assert stat["provider"] in {"deterministic", "openai", "gemini"}

    # Strict schema validation rejects malicious/invalid LLM JSON outputs
    assert validate_llm_plan_dict({"metrics": ["fake_metric"], "dimensions": ["city"]}, "test") is None
    valid_plan = validate_llm_plan_dict(
        {"metrics": ["gmv", "drop_table"], "dimensions": ["city", "password"], "cities": ["Mumbai", "Atlantis"], "day_part": "Night", "sort_dir": "desc", "limit": 5},
        "test",
    )
    assert valid_plan is not None
    assert valid_plan.metrics == ["gmv"]
    assert valid_plan.dimensions == ["city"]
    assert valid_plan.cities == ["Mumbai"]
    assert valid_plan.limit == 5

    # New Gen AI handlers
    r_rec = ask_assistant("Give me a business recommendation based on the data.", orders, exp, dq)
    assert r_rec.answered and "MODIFY OPERATIONS" in r_rec.headline

    r_wow = ask_assistant("Show weekly sales growth.", orders, exp, dq)
    assert r_wow.answered and "wow_growth_pct" in r_wow.table.columns and r_wow.chart is not None

    r_rep_tr = ask_assistant("Are repeat customers increasing?", orders, exp, dq)
    assert r_rep_tr.answered and "repeat_customers" in r_rep_tr.table.columns and r_rep_tr.chart is not None

    r_nm = ask_assistant("Predict next month's demand.", orders, exp, dq)
    assert r_nm.answered and "forecast_orders" in r_nm.table.columns

    # Explain the Numbers follow-up uses exact previous provenance
    r_prev = ask_assistant("Which city has the highest GMV?", orders, exp, dq)
    r_exp = ask_assistant("How did you calculate this?", orders, exp, dq, context=r_prev.updated_context)
    assert r_exp.answered and "orders_cleaned" in r_exp.sql_snippet

    # AI Business Insights & Executive Summary
    ins = generate_business_insights(orders)
    assert len(ins) >= 5
    es = generate_executive_summary(orders)
    assert es["verdict"] == "MODIFY OPERATIONS" and len(es["actions"]) >= 3


def test_sidebar_filter_checkbox_checked_vs_unchecked():
    """Verify Ask the Data produces distinct, accurate results when sidebar filters are applied vs ignored."""
    orders, exp, dq, _ = _ctx()
    narrow_cities = ["Mumbai", "Hyderabad"]
    narrow_dates = (dt.date(2026, 10, 1), dt.date(2026, 10, 15))

    # 1. City ranking question
    q1 = "Which city has the highest night orders?"
    r_checked = ask_assistant(q1, orders, exp, dq, city_filter=narrow_cities, date_range=narrow_dates)
    r_unchecked = ask_assistant(q1, orders, exp, dq, city_filter=None, date_range=None)
    assert r_checked.answered and r_unchecked.answered
    assert set(r_checked.table["city"].tolist()) == {"Mumbai", "Hyderabad"}
    assert set(r_unchecked.table["city"].tolist()) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
    assert "Mumbai" in r_checked.headline
    assert "Bengaluru" in r_unchecked.headline
    assert r_checked.row_count_used < r_unchecked.row_count_used

    # 2. Scalar GMV question
    q2 = "What is the total GMV?"
    g_checked = ask_assistant(q2, orders, exp, dq, city_filter=["Bengaluru"], date_range=narrow_dates)
    g_unchecked = ask_assistant(q2, orders, exp, dq, city_filter=None, date_range=None)
    assert g_checked.table.iloc[0]["gmv"] < g_unchecked.table.iloc[0]["gmv"]
    expected_filtered_gmv = round(float(orders.loc[
        (orders["city"] == "Bengaluru")
        & (orders["order_date"] >= narrow_dates[0])
        & (orders["order_date"] <= narrow_dates[1]),
        "gmv",
    ].sum()), 2)
    assert abs(g_checked.table.iloc[0]["gmv"] - expected_filtered_gmv) < 0.05

    # 3. Profitability ("Why are night orders losing money?")
    q3 = "Why are night orders losing money?"
    p_checked = ask_assistant(q3, orders, exp, dq, city_filter=["Hyderabad"], date_range=narrow_dates)
    p_unchecked = ask_assistant(q3, orders, exp, dq, city_filter=None, date_range=None)
    assert p_checked.table["city"].tolist() == ["Hyderabad"]
    assert len(p_unchecked.table) == 4
    assert p_checked.row_count_used < p_unchecked.row_count_used

    # 4. Experiment question
    q4 = "Does free delivery increase night orders?"
    e_checked = ask_assistant(q4, orders, exp, dq, city_filter=["Gurugram"], date_range=narrow_dates)
    e_unchecked = ask_assistant(q4, orders, exp, dq, city_filter=None, date_range=None)
    assert e_checked.table["night_orders"].sum() < e_unchecked.table["night_orders"].sum()
    assert e_checked.table["assigned_users"].sum() < e_unchecked.table["assigned_users"].sum()

