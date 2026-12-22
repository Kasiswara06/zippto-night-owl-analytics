"""Final evaluation regression tests: refund rate formula, contamination, bonus tables, and 12-answer key."""
from __future__ import annotations

import json
import numpy as np

from src.ask_the_data import ask_assistant
from src.config import PROCESSED_DIR
from src.data_loader import load_processed_data, load_raw_tables


def test_night_vs_day_refund_rate_formula_and_nlq():
    d = load_processed_data()
    raw = load_raw_tables()
    co = d["cleaned_orders"]
    exp = raw["experiment_assignment"]
    dq = d["data_quality_summary"]

    post = co.loc[co["since_launch"]]
    n_s = post.loc[post["is_night"]]
    d_s = post.loc[~post["is_night"]]
    expected_n = n_s["refund_gmv"].sum() / n_s["gmv"].sum() * 100
    expected_d = d_s["refund_gmv"].sum() / d_s["gmv"].sum() * 100

    res = ask_assistant("Compare night and day refund rate.", co, exp, dq)
    assert res.answered
    assert res.plan.metrics[0] == "refund_rate"
    assert {"refund_gmv", "gmv"}.issubset(set(res.plan.metrics))
    assert res.plan.dimensions == ["day_part"]
    # Verify exact formula refunded GMV / GMV * 100 (NOT count-based!)
    n_val = float(res.table.loc[res.table["day_part"] == "Night", "refund_rate"].iloc[0])
    d_val = float(res.table.loc[res.table["day_part"] == "Day", "refund_rate"].iloc[0])
    assert abs(n_val - expected_n) < 0.01
    assert abs(d_val - expected_d) < 0.01
    assert "pp" in res.headline  # percentage-point difference wording!

    # Sign-flip profitability comparison avoids misleading % ratio
    res_cm = ask_assistant("Compare night and day profitability.", co, exp, dq)
    assert res_cm.answered
    assert "+551" not in res_cm.headline


def test_experiment_zero_contamination():
    d = load_processed_data()
    raw = load_raw_tables()
    co = d["cleaned_orders"]
    post = co.loc[co["since_launch"]]
    pn = post.loc[post["is_night"]]

    assert (pn.loc[pn["experiment_group"] == "control", "delivery_fee"] != 25).sum() == 0
    assert (pn.loc[pn["experiment_group"] == "free_delivery", "delivery_fee"] != 0).sum() == 0
    assert pn["experiment_group"].isna().sum() == 0
    assert co.groupby("customer_id")["experiment_group"].nunique().gt(1).sum() == 0
    assert (co.loc[~co["since_launch"], "delivery_fee"] == 0).sum() == 0
    assert (post.loc[~post["is_night"], "delivery_fee"] != 15).sum() == 0


def test_12_answers_and_bonus_tables_regression():
    d = load_processed_data()
    co = d["cleaned_orders"]
    with open(PROCESSED_DIR / "key_metrics.json", "r", encoding="utf-8") as f:
        km = json.load(f)

    post = co.loc[co["since_launch"]]
    pn = post.loc[post["is_night"]]
    pd_ = post.loc[~post["is_night"]]

    assert km["Q1"]["delivered_orders_16w"] == len(co) == 316981
    assert abs(km["Q3"]["night_share_pct"] - (len(pn) / len(post) * 100)) < 1e-4
    assert abs(km["Q4"]["night_aov"] - pn["gmv"].mean()) < 1e-4
    assert abs(km["Q4"]["day_aov"] - pd_["gmv"].mean()) < 1e-4
    assert abs(km["Q5"]["night_on_time_pct"] - (pn["is_on_time"].mean() * 100)) < 1e-4
    assert abs(km["Q6"]["night_cm_per_order"] - pn["contribution_margin"].mean()) < 1e-4
    assert abs(km["Q6"]["day_cm_per_order"] - pd_["contribution_margin"].mean()) < 1e-4
    assert km["Q7"]["worst_city"] == "Hyderabad"
    assert abs(km["Q9"]["night_refund_rate_pct"] - (pn["refund_gmv"].sum() / pn["gmv"].sum() * 100)) < 1e-4
    assert abs(km["Q9"]["day_refund_rate_pct"] - (pd_["refund_gmv"].sum() / pd_["gmv"].sum() * 100)) < 1e-4
    assert km["Q10"]["total_duplicate_rows_removed"] == 3702
    assert km["Q11"]["utc_raw_rows"] == 102224

    # Verify bonus CSVs exist & are non-empty
    for fname in [
        "bonus_breakeven_sensitivity.csv",
        "bonus_rider_store_efficiency.csv",
        "bonus_city_experiment.csv",
        "bonus_pre_vs_post_day.csv",
    ]:
        p = PROCESSED_DIR / fname
        assert p.exists() and p.stat().st_size > 100


def test_senior_analyst_genai_engine_intents():
    d = load_processed_data()
    raw = load_raw_tables()
    co = d["cleaned_orders"]
    exp = raw["experiment_assignment"]
    dq = d["data_quality_summary"]

    # 1. Dynamic runtime schema discovery
    r_sch = ask_assistant("What tables and columns are available?", co, exp, dq)
    assert r_sch.answered and "orders_cleaned" in r_sch.table["table"].tolist()

    # 2. Customer segment contribution
    r_seg = ask_assistant("Which customer segment generates the highest contribution?", co, exp, dq)
    assert r_seg.answered and "total_cm" in r_seg.table.columns and r_seg.chart is not None
    assert "B. Why Did This Happen?" in r_seg.analyst_sections

    # 3. CM decline driver decomposition
    r_dec = ask_assistant("What caused the decline in contribution margin?", co, exp, dq)
    assert r_dec.answered and "cm_impact_inr_ord" in r_dec.table.columns and r_dec.chart is not None
    assert "F. Recommendation" in r_dec.analyst_sections

    # 4. Discount vs profitability correlation + scatter plot
    r_disc = ask_assistant("What is the relationship between discounts and profitability?", co, exp, dq)
    assert r_disc.answered and "disc_bucket" in r_disc.table.columns and r_disc.chart is not None
    assert "Pearson" in r_disc.headline and "G. Limitations" in r_disc.analyst_sections

    # 5. Delivery/rider cost +10% sensitivity
    r_rid = ask_assistant("What would happen if delivery costs increased by 10%?", co, exp, dq)
    assert r_rid.answered and "rider_cost_delta" in r_rid.table.columns and r_rid.chart is not None

    # 6. Before vs after launch comparison
    r_ba = ask_assistant("Compare before and after launch.", co, exp, dq)
    assert r_ba.answered and len(r_ba.table) == 2 and r_ba.chart is not None

    # 7. Broad Compare Night and Day profitability shows BOTH sides & rich matrix
    r_nd = ask_assistant("Compare Night and Day profitability.", co, exp, dq)
    assert r_nd.answered and set(r_nd.table["day_part"].tolist()) == {"Night", "Day"}
    assert {"gmv", "refund_gmv", "refund_rate", "orders", "cm_per_order"}.issubset(set(r_nd.table.columns))

    # 8. Which city has the highest refund rate?
    r_rf = ask_assistant("Which city has the highest refund rate?", co, exp, dq)
    assert r_rf.answered and len(r_rf.table) == 4 and "refund_rate" in r_rf.table.columns
    assert r_rf.table.iloc[0]["refund_rate"] >= r_rf.table.iloc[-1]["refund_rate"]

    # 9. Recommend whether Zippto should continue Night Owl operations
    r_rec = ask_assistant("Recommend whether Zippto should continue Night Owl operations.", co, exp, dq)
    assert r_rec.answered and "MODIFY OPERATIONS" in r_rec.headline


def test_all_12_business_questions_and_phrasings_via_nlq():
    """Verify Ask the Data answers all 12 business questions & key phrasings accurately."""
    d = load_processed_data()
    raw = load_raw_tables()
    co = d["cleaned_orders"]
    exp = raw["experiment_assignment"]
    dq = d["data_quality_summary"]

    # Night share phrasings (Q3)
    for q in ["What percentage of orders are night orders?", "What share of orders since launch are night orders?"]:
        r = ask_assistant(q, co, exp, dq)
        assert r.answered and "16.89%" in r.headline and "83.11%" in r.headline and r.chart is not None

    # Repeat phrasing (Q8)
    r8 = ask_assistant("What percentage of night customers placed at least two night orders?", co, exp, dq)
    assert r8.answered and "85.72%" in r8.headline and "7,687" in r8.headline and "8,968" in r8.headline

    # Refund rate comparative phrasing (Q9) includes BOTH Night & Day + GMV + refund_gmv + orders!
    r9 = ask_assistant("What is the refund rate for night and day orders since launch?", co, exp, dq)
    assert r9.answered and "2.72%" in r9.headline and "1.81%" in r9.headline and "pp" in r9.headline
    assert {"day_part", "refund_rate", "refund_gmv", "gmv", "orders"}.issubset(set(r9.table.columns))

    # Both-sides comparative headlines for Q4, Q5, Q6
    r4 = ask_assistant("What is the AOV for night and day orders since launch?", co, exp, dq)
    assert "475.08" in r4.headline and "575.30" in r4.headline
    r5 = ask_assistant("What is the on-time delivery percentage for night and day orders?", co, exp, dq)
    assert "80.31%" in r5.headline and "66.58%" in r5.headline
    r6 = ask_assistant("What is the contribution margin per order for night and day orders?", co, exp, dq)
    assert "97.17" in r6.headline and "-₹21.52" in r6.headline

    # Focused DQ headlines (Q10, Q11)
    r10 = ask_assistant("How many duplicate order rows were removed?", co, exp, dq)
    assert r10.answered and "3,702" in r10.headline and "1,133" in r10.headline and "2,569" in r10.headline
    r11 = ask_assistant("How many raw order rows were stamped in UTC?", co, exp, dq)
    assert r11.answered and "102,224" in r11.headline

    # Midnight to 4 AM count & Q12 experiment
    rm = ask_assistant("How many orders happened between midnight and 4 AM?", co, exp, dq)
    assert rm.answered and "29,343" in rm.headline
    r12 = ask_assistant("What is the free-delivery experiment impact on orders per user?", co, exp, dq)
    assert r12.answered and "+14.85%" in r12.headline and "0.7467" in r12.headline and "0.6501" in r12.headline


