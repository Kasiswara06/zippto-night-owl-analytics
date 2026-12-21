"""Unit tests for data cleaning, timezone conversion, city normalization, and deduplication."""
import pandas as pd

from src.data_cleaning import normalize_city, normalize_timestamps_to_ist
from src.data_loader import load_processed_data


def test_normalize_city_variants():
    raw = pd.Series(["Bengaluru", "bengaluru ", "Bangalore", "BLR", "Bombay", "mumbai", "Gurgaon", "gurugram", "Hyd", "hyderabad "])
    expected = ["Bengaluru", "Bengaluru", "Bengaluru", "Bengaluru", "Mumbai", "Mumbai", "Gurugram", "Gurugram", "Hyderabad", "Hyderabad"]
    assert normalize_city(raw).tolist() == expected


def test_utc_to_ist_selective_conversion():
    ts = pd.Series(["2026-09-27T18:30:00Z", "2026-09-28 00:00:00", "2026-09-27T22:29:59Z", "2026-09-28 04:00:00"])
    src = pd.Series(["legacy_pos", "app", "legacy_pos", "app"])
    ist, is_utc = normalize_timestamps_to_ist(ts, src)
    assert is_utc.tolist() == [True, False, True, False]
    assert str(ist.iloc[0]) == "2026-09-28 00:00:00"  # midnight launch boundary!
    assert str(ist.iloc[1]) == "2026-09-28 00:00:00"
    assert str(ist.iloc[2]) == "2026-09-28 03:59:59"  # still night!
    assert str(ist.iloc[3]) == "2026-09-28 04:00:00"  # day!


def test_cleaned_dataset_integrity():
    data = load_processed_data()
    orders = data["cleaned_orders"]
    refunds = data["refunds"]
    dq = dict(zip(data["data_quality_summary"]["metric"], data["data_quality_summary"]["value"]))

    assert orders["order_id"].nunique() == len(orders)
    assert set(orders["city"].unique()) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
    assert (orders["status"] == "DELIVERED").all()
    assert (~orders["is_test"]).all()
    assert dq["reconciliation_check_diff"] == 0
    assert refunds["is_matched"].all()
    assert orders["delivered_minutes"].isna().sum() == 0
    assert ((orders["discount"] > orders["gmv"]).sum()) == 0
    # Midnight window correctness
    night = orders.loc[orders["is_night"]]
    assert (night["hour_ist"] >= 0).all() and (night["hour_ist"] < 4).all()
    assert ((~orders["since_launch"]) & orders["is_night"]).sum() == 0
