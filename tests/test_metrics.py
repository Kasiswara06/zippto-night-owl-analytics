"""Unit tests for all 12 business metrics."""
import json
from src.config import PROCESSED_DIR
from src.data_loader import load_processed_data, load_raw_tables
from src.metrics import compute_12_business_answers


def test_business_questions_consistency():
    data = load_processed_data()
    raw = load_raw_tables()
    ans = compute_12_business_answers(
        data["cleaned_orders"], data["data_quality_summary"], raw["experiment_assignment"]
    )
    with open(PROCESSED_DIR / "key_metrics.json", "r", encoding="utf-8") as f:
        km = json.load(f)

    assert ans["Q1"]["delivered_orders_16w"] == 316981
    assert ans["Q10"]["total_duplicate_rows_removed"] == 3702
    assert ans["Q11"]["utc_raw_rows"] == 102224
    assert ans["Q7"]["worst_city"] == "Hyderabad"
    assert abs(ans["Q3"]["night_share_pct"] - km["Q3"]["night_share_pct"]) < 1e-6
    assert abs(ans["Q8"]["night_repeat_rate_pct"] - km["Q8"]["night_repeat_rate_pct"]) < 1e-6
    assert abs(ans["Q12"]["lift_pct"] - km["Q12"]["lift_pct"]) < 1e-6
    assert 0 <= ans["Q5"]["night_on_time_pct"] <= 100
    assert 0 <= ans["Q9"]["night_refund_rate_pct"] <= 100
