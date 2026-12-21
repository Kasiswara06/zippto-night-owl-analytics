"""Unit tests for unit economics formulas and store-night ledger reconciliation."""
import numpy as np
from src.data_loader import load_processed_data
from src.unit_economics import compute_all_unit_economics_tables


def test_financial_formulas_and_ledger():
    data = load_processed_data()
    orders = data["cleaned_orders"]
    ledger = data["store_night_ledger"]

    # Net GMV formula
    assert np.allclose(orders["net_gmv"], orders["gmv"] - orders["refund_gmv"], atol=1e-6)
    # Net revenue formula
    expected_net_rev = (orders["gmv"] - orders["discount"]) * 0.22 + orders["delivery_fee"]
    assert np.allclose(orders["net_revenue"], expected_net_rev, atol=1e-6)
    # Packaging cost exact
    assert np.allclose(orders["packaging_cost"], 7.0)
    # Rider cost matches hourly schedule (night=58)
    assert np.allclose(orders.loc[orders["is_night"], "rider_cost"], 58.0)
    # Contribution margin formula
    expected_cm = (
        orders["net_revenue"]
        - orders["rider_cost"]
        - orders["packaging_cost"]
        - orders["night_store_cost_allocated"]
    )
    assert np.allclose(orders["contribution_margin"], expected_cm, atol=1e-5)
    # Store-night ledger completeness (16 stores x 56 nights = 896)
    assert len(ledger) == 896
    assert np.isclose(ledger["night_store_cost"].sum(), 896 * 2300.0)
    # Allocated cost sums exactly to ledger
    post_night = orders.loc[orders["since_launch"] & orders["is_night"]]
    assert np.isclose(post_night["night_store_cost_allocated"].sum(), ledger["night_store_cost"].sum(), atol=0.01)

    ue = compute_all_unit_economics_tables(orders, ledger)
    assert np.isclose(ue["city_night"]["contribution_margin"].sum(), post_night["contribution_margin"].sum(), atol=0.01)
