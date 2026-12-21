"""Master pipeline runner: cleans data, computes all analytics, saves exports."""
from __future__ import annotations

import json
from pathlib import Path

from src.config import PROCESSED_DIR, RAW_DIR, REPORTS_DIR
from src.data_cleaning import clean_orders_pipeline
from src.data_loader import load_raw_tables
from src.experiment_analysis import run_full_experiment_analysis
from src.forecasting import forecast_night_demand
from src.metrics import compute_12_business_answers
from src.unit_economics import compute_all_unit_economics_tables


def run_all() -> dict:
    # 1. Cleaning pipeline
    cleaned = clean_orders_pipeline(RAW_DIR, PROCESSED_DIR, REPORTS_DIR)
    orders = cleaned["cleaned_orders"]
    ledger = cleaned["store_night_ledger"]
    dq_summary = cleaned["dq_summary"]

    raw = load_raw_tables(RAW_DIR)
    customers = raw["customers"]
    exp_assign = raw["experiment_assignment"]

    # 2. All 12 business answers
    answers = compute_12_business_answers(orders, dq_summary, exp_assign)

    # 3. Unit economics tables
    ue = compute_all_unit_economics_tables(orders, ledger)
    for name, df in ue.items():
        df.to_csv(PROCESSED_DIR / f"ue_{name}.csv", index=False)

    # 4. Experiment, novelty & customer spillover
    exp_res = run_full_experiment_analysis(orders, customers, exp_assign)
    exp_res["outcomes"].to_csv(PROCESSED_DIR / "exp_outcomes.csv", index=False)
    exp_res["weekly_novelty"].to_csv(PROCESSED_DIR / "exp_weekly_novelty.csv", index=False)
    exp_res["balance"]["balance_table"].to_csv(PROCESSED_DIR / "exp_balance.csv", index=False)
    exp_res["cohorts"]["cohort_summary"].to_csv(PROCESSED_DIR / "cohort_summary.csv", index=False)
    exp_res["cohorts"]["weekly_day_by_cohort"].to_csv(PROCESSED_DIR / "cohort_weekly_day.csv", index=False)
    exp_res["cohorts"]["city_customer_summary"].to_csv(PROCESSED_DIR / "city_customer_summary.csv", index=False)

    # 5. Four-week demand forecast
    fc = forecast_night_demand(orders, horizon=4)
    fc["forecast"].to_csv(PROCESSED_DIR / "forecast_4w.csv", index=False)
    fc["comparison"].to_csv(PROCESSED_DIR / "forecast_model_comparison.csv", index=False)
    fc["validation_detail"].to_csv(PROCESSED_DIR / "forecast_validation_detail.csv", index=False)

    # Print comprehensive verified summary
    print("\n================ 12 BUSINESS ANSWERS ================")
    print(f"Q1  Delivered orders (16w): {answers['Q1']['delivered_orders_16w']:,}")
    print("Q2  Net GMV by city since launch (ranked):")
    print(answers["Q2"]["city_net_gmv_ranked"].to_string(index=False))
    print(f"Q3  Night share since launch: {answers['Q3']['night_share_pct']:.2f}% ({answers['Q3']['night_orders']:,} / {answers['Q3']['total_post_launch_orders']:,})")
    print(f"Q4  AOV since launch: Night=₹{answers['Q4']['night_aov']:.2f} | Day=₹{answers['Q4']['day_aov']:.2f}")
    print(f"Q5  On-time % since launch: Night={answers['Q5']['night_on_time_pct']:.2f}% | Day={answers['Q5']['day_on_time_pct']:.2f}%")
    print(f"Q6  CM/order since launch: Night=₹{answers['Q6']['night_cm_per_order']:.2f} (pre-store ₹{answers['Q6']['night_cm_before_store_per_order']:.2f}, total ₹{answers['Q6']['night_total_cm']:,.2f}) | Day=₹{answers['Q6']['day_cm_per_order']:.2f} (total ₹{answers['Q6']['day_total_cm']:,.2f})")
    print(f"Q7  Worst city (CM/night order): {answers['Q7']['worst_city']} (₹{answers['Q7']['worst_city_cm_per_order']:.2f})")
    print(answers["Q7"]["city_table"].to_string(index=False))
    print(f"Q8  Night repeat rate: {answers['Q8']['night_repeat_rate_pct']:.2f}% ({answers['Q8']['repeat_customers']:,} / {answers['Q8']['night_customers']:,})")
    print(f"Q9  Refund rate since launch: Night={answers['Q9']['night_refund_rate_pct']:.2f}% | Day={answers['Q9']['day_refund_rate_pct']:.2f}%")
    print(f"Q10 Duplicate rows removed: {answers['Q10']['total_duplicate_rows_removed']:,} ({answers['Q10']['exact_duplicates']:,} exact + {answers['Q10']['normalized_only_duplicates']:,} norm)")
    print(f"Q11 Raw UTC rows: {answers['Q11']['utc_raw_rows']:,}")
    q12 = answers["Q12"]
    print(f"Q12 Experiment: Free={q12['free_delivery_rate']:.4f} ({q12['free_delivery_night_orders']:,}/{q12['n_free_delivery']:,}) vs Ctrl={q12['control_rate']:.4f} ({q12['control_night_orders']:,}/{q12['n_control']:,}) | Lift={q12['lift_pct']:+.2f}%")

    print("\n================ UNIT ECONOMICS (NIGHT WATERFALL) ================")
    print(ue["waterfall_night"].to_string(index=False))

    print("\n================ HOURLY NIGHT UNIT ECONOMICS ================")
    print(ue["hourly_post"][ue["hourly_post"]["hour_ist"] < 8][["hour_ist","orders","aov","net_rev_per_order","rider_cost_per_order","store_cost_per_order","cm_before_store_per_order","cm_per_order","on_time_pct"]].to_string(index=False))

    print("\n================ EXPERIMENT BALANCE ================")
    b = exp_res["balance"]
    print(f"SRM: {b['n_free_delivery']:,} vs {b['n_control']:,} ({b['share_free_delivery_pct']:.2f}%), p={b['srm_p_value']:.4f} | City chi2 p={b['city_p_value']:.4f}")
    print(b["balance_table"].to_string(index=False))

    print("\n================ EXPERIMENT OUTCOMES ================")
    print(exp_res["outcomes"][["metric","level","free_delivery","control","abs_diff","rel_lift_pct","ci_95_low","ci_95_high","p_value","p_value_fdr"]].to_string(index=False))

    print("\n================ WEEKLY NOVELTY EFFECT ================")
    print(f"Early lift (W1-W4 post-launch): {exp_res['early_lift_pct_w1_w4']:+.2f}% | Late lift (W5-W8 post-launch): {exp_res['late_lift_pct_w5_w8']:+.2f}%")
    print(exp_res["weekly_novelty"][["week_label","t_conv_pct","c_conv_pct","conv_lift_pct","t_freq","c_freq","freq_lift_pct","t_cm_per_order","c_cm_per_order","day_freq_lift_pct"]].to_string(index=False))

    print("\n================ COHORT COMPARISON (CORRELATION!) ================")
    print(exp_res["cohorts"]["cohort_summary"].to_string(index=False))

    print("\n================ FORECAST COMPARISON ================")
    print(fc["comparison"].to_string(index=False))
    print("Best model:", fc["best_model"])
    print(fc["forecast"].to_string(index=False))

    # Serialize key metrics JSON for reports/PDF/tests
    def _clean_json(obj):
        if isinstance(obj, dict):
            return {k: _clean_json(v) for k, v in obj.items() if not hasattr(v, "to_dict")}
        return obj

    key_metrics = {
        "Q1": answers["Q1"],
        "Q2": answers["Q2"]["city_net_gmv_ranked"].to_dict(orient="records"),
        "Q3": answers["Q3"],
        "Q4": answers["Q4"],
        "Q5": answers["Q5"],
        "Q6": answers["Q6"],
        "Q7": {"worst_city": answers["Q7"]["worst_city"], "worst_city_cm_per_order": answers["Q7"]["worst_city_cm_per_order"], "city_table": answers["Q7"]["city_table"].to_dict(orient="records")},
        "Q8": answers["Q8"],
        "Q9": answers["Q9"],
        "Q10": answers["Q10"],
        "Q11": answers["Q11"],
        "Q12": answers["Q12"],
        "novelty": {"early_lift_pct_w1_w4": exp_res["early_lift_pct_w1_w4"], "late_lift_pct_w5_w8": exp_res["late_lift_pct_w5_w8"]},
        "best_forecast_model": fc["best_model"],
    }
    with open(PROCESSED_DIR / "key_metrics.json", "w", encoding="utf-8") as f:
        json.dump(key_metrics, f, indent=2)

    return {"cleaned": cleaned, "answers": answers, "ue": ue, "exp": exp_res, "fc": fc}


if __name__ == "__main__":
    run_all()
