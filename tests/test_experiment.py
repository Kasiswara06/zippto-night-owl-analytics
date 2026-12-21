"""Unit tests for randomized experiment denominators, balance, and inference."""
import pandas as pd
from src.data_loader import load_processed_data, load_raw_tables
from src.experiment_analysis import (
    build_user_experiment_table,
    check_randomization_balance,
    _two_prop_test,
)


def test_experiment_denominator_uses_all_assigned_users():
    data = load_processed_data()
    raw = load_raw_tables()
    users = build_user_experiment_table(
        data["cleaned_orders"], raw["customers"], raw["experiment_assignment"]
    )
    assert len(users) == 42000
    assert users["customer_id"].nunique() == 42000
    # Inactive users must remain in ITT denominator
    assert (users["night_orders"] == 0).sum() > 0

    bal = check_randomization_balance(users)
    assert bal["n_free_delivery"] == 21098
    assert bal["n_control"] == 20902
    assert bal["dup_assignments"] == 0
    assert bal["missing_group"] == 0
    assert bal["srm_p_value"] > 0.05  # No Sample Ratio Mismatch


def test_two_prop_test_sanity():
    lo, hi, p, diff = _two_prop_test(500, 1000, 400, 1000)
    assert abs(diff - 0.10) < 1e-6
    assert lo < diff < hi
    assert p < 0.001
