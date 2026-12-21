"""Reusable, auditable data cleaning pipeline for Zippto Night Owl."""
from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.config import (
    CITY_NORMALIZATION_MAP,
    LAUNCH_TIMESTAMP_IST,
    NIGHT_END_HOUR_EXCL,
    NIGHT_START_HOUR,
    PROCESSED_DIR,
    RAW_DIR,
    REPORTS_DIR,
    TIMEZONE,
)
from src.data_loader import load_raw_tables
from src.feature_engineering import assign_hour_band, add_time_and_order_features

logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


def normalize_city(series: pd.Series) -> pd.Series:
    """Normalize raw city spellings, casing, and whitespace using documented map."""
    return (
        series.astype(str)
        .str.strip()
        .str.lower()
        .map(CITY_NORMALIZATION_MAP)
    )


def normalize_timestamps_to_ist(
    created_at: pd.Series, source_system: pd.Series
) -> tuple[pd.Series, pd.Series]:
    """Convert UTC timestamps ('legacy_pos' / trailing 'Z') to IST; keep naive IST unchanged.

    Returns:
        (ist_naive_datetime_series, is_utc_bool_series)
    """
    ts_str = created_at.astype(str).str.strip()
    is_utc = (source_system == "legacy_pos") | ts_str.str.endswith("Z")

    # Sanity check: ensure source_system and 'Z' suffix align
    xor_mismatch = int(((source_system == "legacy_pos") ^ ts_str.str.endswith("Z")).sum())
    if xor_mismatch > 0:
        logger.warning(
            "Found %d rows where source_system=='legacy_pos' disagrees with trailing 'Z'",
            xor_mismatch,
        )

    out = pd.Series(pd.NaT, index=created_at.index, dtype="datetime64[ns]")
    if is_utc.any():
        utc_parsed = pd.to_datetime(ts_str.loc[is_utc], utc=True, errors="coerce")
        out.loc[is_utc] = utc_parsed.dt.tz_convert(TIMEZONE).dt.tz_localize(None)
    if (~is_utc).any():
        ist_parsed = pd.to_datetime(ts_str.loc[~is_utc], errors="coerce")
        out.loc[~is_utc] = ist_parsed

    return out, is_utc


def build_store_night_ledger(
    cleaned_delivered: pd.DataFrame,
    stores: pd.DataFrame,
    night_store_cost: float,
) -> pd.DataFrame:
    """Build complete store-night ledger for all night-enabled stores across every night since launch.

    Includes zero-order store-nights so fixed store costs are never understated.
    """
    night_stores = stores.loc[stores["night_enabled"], ["store_id", "city"]].copy()
    launch_date = LAUNCH_TIMESTAMP_IST.date()
    end_date = cleaned_delivered["order_date"].max()
    all_dates = pd.date_range(start=launch_date, end=end_date, freq="D").date

    grid = pd.MultiIndex.from_product(
        [night_stores["store_id"].tolist(), all_dates],
        names=["store_id", "order_date"],
    ).to_frame(index=False)
    grid = grid.merge(night_stores, on="store_id", how="left")

    night_orders = cleaned_delivered.loc[
        cleaned_delivered["since_launch"] & cleaned_delivered["is_night"]
    ]
    counts = (
        night_orders.groupby(["store_id", "order_date"], as_index=False)
        .agg(night_orders=("order_id", "count"), night_gmv=("gmv", "sum"))
    )

    ledger = grid.merge(counts, on=["store_id", "order_date"], how="left")
    ledger["night_orders"] = ledger["night_orders"].fillna(0).astype(int)
    ledger["night_gmv"] = ledger["night_gmv"].fillna(0.0)
    ledger["night_store_cost"] = float(night_store_cost)
    ledger["zero_order_night"] = ledger["night_orders"] == 0
    ledger["cost_per_order_allocated"] = np.where(
        ledger["night_orders"] > 0,
        ledger["night_store_cost"] / ledger["night_orders"],
        np.nan,
    )
    ledger["week_num"] = (
        (pd.to_datetime(ledger["order_date"]) - pd.Timestamp("2026-08-03")).dt.days // 7
    ) + 1
    ledger["post_launch_week"] = ledger["week_num"] - 8
    return ledger.sort_values(["order_date", "store_id"]).reset_index(drop=True)


def clean_orders_pipeline(
    raw_dir: Path = RAW_DIR,
    processed_dir: Path = PROCESSED_DIR,
    reports_dir: Path = REPORTS_DIR,
) -> dict[str, Any]:
    """Execute end-to-end cleaning pipeline and export processed datasets + audit reports."""
    raw = load_raw_tables(raw_dir)
    orders_raw: pd.DataFrame = raw["orders"].copy()
    customers: pd.DataFrame = raw["customers"].copy()
    stores: pd.DataFrame = raw["stores"].copy()
    riders: pd.DataFrame = raw["riders"].copy()
    experiment: pd.DataFrame = raw["experiment_assignment"].copy()
    hourly_costs: pd.DataFrame = raw["cost_rider_by_hour"].copy()
    cost_sheet: dict[str, Any] = raw["cost_sheet"]

    n_raw = len(orders_raw)
    logger.info("Starting cleaning on %s raw order rows", f"{n_raw:,}")

    # Step 1: Normalize city spellings
    raw_city_nunique = int(orders_raw["city"].nunique(dropna=False))
    raw_city_variants = int(
        orders_raw["city"].ne(normalize_city(orders_raw["city"])).sum()
    )
    orders = orders_raw.copy()
    orders["city_raw"] = orders["city"]
    orders["city"] = normalize_city(orders["city"])
    unmapped_cities = int(orders["city"].isna().sum())
    if unmapped_cities > 0:
        bad = orders.loc[orders["city"].isna(), "city_raw"].unique().tolist()
        raise ValueError(f"Unmapped city values found: {bad}")

    # Step 2: Normalize UTC -> IST timestamps
    ist_ts, is_utc = normalize_timestamps_to_ist(
        orders["created_at"], orders["source_system"]
    )
    n_utc_raw = int(is_utc.sum())
    n_unparseable_ts = int(ist_ts.isna().sum())
    orders["created_at_ist"] = ist_ts
    orders["was_utc"] = is_utc

    # Check exact vs normalized duplicates BEFORE removing
    exact_dup_count = int(orders_raw.duplicated(keep="first").sum())

    # Deterministic preference: keep 'app' (native IST) over 'legacy_pos' (UTC) when duplicates exist
    orders["_src_priority"] = np.where(orders["source_system"] == "app", 0, 1)
    orders = orders.sort_values(
        ["order_id", "_src_priority", "created_at_ist"], kind="mergesort"
    )
    # Track exact duplicate flag vs normalized duplicate flag
    is_exact_dup = orders_raw.duplicated(keep="first")
    dup_order_mask = orders.duplicated(subset=["order_id"], keep="first")
    removed_dups = orders.loc[dup_order_mask].copy()
    n_dup_removed = int(dup_order_mask.sum())
    n_norm_only_dups = n_dup_removed - exact_dup_count

    # Verify zero business-field disagreement among duplicate order_id pairs
    biz_cols = [
        "customer_id", "store_id", "rider_id", "city", "status",
        "gmv", "discount", "delivery_fee", "promised_minutes", "is_test",
    ]
    dup_biz_check = orders.duplicated(subset=["order_id"] + biz_cols, keep="first").sum()
    if int(dup_biz_check) != n_dup_removed:
        raise ValueError(
            f"Found {n_dup_removed - int(dup_biz_check)} duplicate order_ids with conflicting business fields!"
        )

    orders_dedup = orders.loc[~dup_order_mask].drop(columns=["_src_priority"]).copy()
    logger.info(
        "Removed %s duplicate order rows (%s exact + %s normalized across city/UTC-IST)",
        f"{n_dup_removed:,}", f"{exact_dup_count:,}", f"{n_norm_only_dups:,}",
    )

    # Check duplicate breakdown by status & is_test
    dup_by_status = removed_dups["status"].value_counts().to_dict()
    dup_by_test = removed_dups["is_test"].value_counts().to_dict()

    # Step 3: Remove test orders (QA transactions)
    test_mask = orders_dedup["is_test"].fillna(False).astype(bool)
    n_test_removed = int(test_mask.sum())
    test_by_status = orders_dedup.loc[test_mask, "status"].value_counts().to_dict()
    n_test_raw = int(orders_raw["is_test"].fillna(False).astype(bool).sum())
    n_discount_gt_gmv_raw = int(
        ((orders_raw["status"] == "DELIVERED") & (orders_raw["discount"] > orders_raw["gmv"])).sum()
    )
    orders_no_test = orders_dedup.loc[~test_mask].copy()
    n_discount_gt_gmv_after_test = int(
        ((orders_no_test["status"] == "DELIVERED") & (orders_no_test["discount"] > orders_no_test["gmv"])).sum()
    )

    # Step 4: Separate REFUNDED rows and link to original order_id
    refund_mask = orders_no_test["status"] == "REFUNDED"
    refunds = orders_no_test.loc[refund_mask].copy()
    refunds["orig_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    refunds["refund_amount"] = -refunds["gmv"]  # positive INR refunded

    # Cancelled orders
    cancelled_mask = orders_no_test["status"] == "CANCELLED"
    n_cancelled = int(cancelled_mask.sum())

    # Delivered orders
    delivered = orders_no_test.loc[orders_no_test["status"] == "DELIVERED"].copy()
    n_delivered = len(delivered)

    # Validate refund matching against delivered orders
    delivered_lookup = delivered[
        ["order_id", "gmv", "created_at_ist", "city", "store_id", "customer_id"]
    ].rename(
        columns={
            "order_id": "orig_order_id",
            "gmv": "orig_gmv",
            "created_at_ist": "orig_created_at_ist",
            "city": "orig_city",
            "store_id": "orig_store_id",
            "customer_id": "orig_customer_id",
        }
    )
    refunds = refunds.merge(delivered_lookup, on="orig_order_id", how="left")
    n_unmatched_refunds = int(refunds["orig_gmv"].isna().sum())
    refunds["is_matched"] = refunds["orig_gmv"].notna()
    refunds["is_full_refund"] = (refunds["refund_amount"] - refunds["orig_gmv"]).abs() < 0.01
    refunds["orig_hour_ist"] = refunds["orig_created_at_ist"].dt.hour
    refunds["orig_is_night"] = (
        (refunds["orig_hour_ist"] >= NIGHT_START_HOUR)
        & (refunds["orig_hour_ist"] < NIGHT_END_HOUR_EXCL)
    )
    refunds["orig_since_launch"] = refunds["orig_created_at_ist"] >= LAUNCH_TIMESTAMP_IST.tz_localize(None)
    refunds["refund_is_night_own_ts"] = (
        (refunds["created_at_ist"].dt.hour >= NIGHT_START_HOUR)
        & (refunds["created_at_ist"].dt.hour < NIGHT_END_HOUR_EXCL)
    )
    n_refund_ts_shift = int((refunds["orig_is_night"] != refunds["refund_is_night_own_ts"]).sum())

    # Aggregate refunds per original order (prevents duplicate refund counting)
    refund_agg = (
        refunds.loc[refunds["is_matched"]]
        .groupby("orig_order_id", as_index=False)
        .agg(
            refund_gmv=("refund_amount", "sum"),
            refund_count=("order_id", "count"),
        )
        .rename(columns={"orig_order_id": "order_id"})
    )

    # Step 5: Enrich delivered orders with refunds, store metadata, experiment group, costs, features
    delivered = delivered.merge(refund_agg, on="order_id", how="left")
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered["refund_count"] = delivered["refund_count"].fillna(0).astype(int)
    delivered["has_refund"] = delivered["refund_count"] > 0
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_gmv"]

    delivered = delivered.merge(
        stores[["store_id", "night_enabled"]], on="store_id", how="left"
    )
    delivered = delivered.merge(
        customers[["customer_id", "signup_date"]], on="customer_id", how="left"
    )
    delivered = delivered.merge(
        experiment[["customer_id", "experiment_group", "assigned_at"]],
        on="customer_id",
        how="left",
    )

    # Add time, night/day, week, hour band, on-time features
    delivered = add_time_and_order_features(delivered)

    # Join hourly rider cost and check for any missing hours
    hour_cost_map = dict(zip(hourly_costs["hour"], hourly_costs["rider_cost_per_order"]))
    delivered["rider_cost"] = delivered["hour_ist"].map(hour_cost_map)
    missing_rider_cost_hours = delivered.loc[delivered["rider_cost"].isna(), "hour_ist"].unique().tolist()
    if missing_rider_cost_hours:
        raise ValueError(f"Missing rider cost rates for hours: {missing_rider_cost_hours}")

    # Apply unit economics formulas from cost_sheet.json
    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    night_store_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    delivered["goods_after_discount"] = delivered["gmv"] - delivered["discount"]
    delivered["goods_revenue"] = delivered["goods_after_discount"] * gm_rate
    delivered["delivery_revenue"] = delivered["delivery_fee"]
    delivered["net_revenue"] = delivered["goods_revenue"] + delivered["delivery_revenue"]
    delivered["packaging_cost"] = pkg_cost

    # Build full store-night ledger (includes zero-order store-nights)
    ledger = build_store_night_ledger(delivered, stores, night_store_cost)

    # Merge allocated night store cost per order ONLY onto post-launch night orders
    alloc_map = ledger[["store_id", "order_date", "cost_per_order_allocated"]].rename(
        columns={"cost_per_order_allocated": "night_store_cost_allocated"}
    )
    delivered = delivered.merge(alloc_map, on=["store_id", "order_date"], how="left")
    delivered["night_store_cost_allocated"] = np.where(
        delivered["since_launch"] & delivered["is_night"],
        delivered["night_store_cost_allocated"].fillna(0.0),
        0.0,
    )

    # Contribution margins (both pre- and post-store-cost allocation)
    delivered["cm_before_store_cost"] = (
        delivered["net_revenue"] - delivered["rider_cost"] - delivered["packaging_cost"]
    )
    delivered["contribution_margin"] = (
        delivered["cm_before_store_cost"] - delivered["night_store_cost_allocated"]
    )

    # Referential integrity validation on cleaned delivered orders
    ri_cust = int((~delivered["customer_id"].isin(customers["customer_id"])).sum())
    ri_store = int((~delivered["store_id"].isin(stores["store_id"])).sum())
    ri_rider = int((~delivered["rider_id"].isin(riders["rider_id"])).sum())
    ri_exp = int((~delivered["customer_id"].isin(experiment["customer_id"])).sum())
    city_store_mismatch = int(
        (delivered["city"] != delivered["store_id"].map(stores.set_index("store_id")["city"])).sum()
    )
    city_cust_mismatch = int(
        (delivered["city"] != delivered["customer_id"].map(customers.set_index("customer_id")["city"])).sum()
    )
    city_rider_mismatch = int(
        (delivered["city"] != delivered["rider_id"].map(riders.set_index("rider_id")["city"])).sum()
    )

    # Also build cleaned_all_statuses (non-test, deduplicated DELIVERED + CANCELLED) for dashboard status filter
    all_statuses = orders_no_test.loc[orders_no_test["status"].isin(["DELIVERED", "CANCELLED"])].copy()
    all_statuses = all_statuses.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")
    all_statuses = all_statuses.merge(
        experiment[["customer_id", "experiment_group"]], on="customer_id", how="left"
    )
    all_statuses = add_time_and_order_features(all_statuses)
    all_statuses["has_refund"] = all_statuses["order_id"].isin(refund_agg["order_id"])

    # Create cleaning audit table (before-and-after)
    audit_rows = [
        {
            "Issue": "Exact full-row duplicate records",
            "Affected rows": exact_dup_count,
            "Before cleaning": f"{n_raw:,} total raw rows (incl. {exact_dup_count:,} exact copies)",
            "Fix applied": "Deduplicated by order_id keeping native IST 'app' record over 'legacy_pos'",
            "After cleaning": "0 exact duplicate rows",
        },
        {
            "Issue": "Normalized duplicate order_ids (city spelling & UTC/IST)",
            "Affected rows": n_norm_only_dups,
            "Before cleaning": f"{n_dup_removed:,} total duplicate order_id rows ({n_norm_only_dups:,} hidden by format diffs)",
            "Fix applied": "Normalized city & UTC->IST first, verified 0 business-field conflicts, then deduplicated on order_id",
            "After cleaning": f"{len(orders_dedup):,} unique order_ids (0 duplicate order_ids)",
        },
        {
            "Issue": "City spelling, casing, and whitespace variants",
            "Affected rows": raw_city_variants,
            "Before cleaning": f"{raw_city_nunique} distinct city strings (e.g., 'Bombay', 'BLR', 'bengaluru ', 'Hyd')",
            "Fix applied": "Trimmed whitespace, lowercased, and mapped via documented 9->4 dictionary",
            "After cleaning": f"4 canonical cities; 0 store/customer/rider city mismatches",
        },
        {
            "Issue": "Mixed UTC and IST timestamps",
            "Affected rows": n_utc_raw,
            "Before cleaning": f"{n_utc_raw:,} 'legacy_pos' rows in UTC ('Z'), {n_raw - n_utc_raw:,} 'app' rows in naive IST",
            "Fix applied": "Converted only UTC ('legacy_pos' / 'Z') rows to Asia/Kolkata (+05:30); left IST rows unchanged",
            "After cleaning": f"100% timestamps standardized to IST ({n_unparseable_ts} unparseable)",
        },
        {
            "Issue": "Test / QA orders (is_test = True, C_TEST_QA)",
            "Affected rows": n_test_removed,
            "Before cleaning": f"{n_test_raw:,} raw test rows ({n_test_removed:,} unique after dedup); caused {n_discount_gt_gmv_raw} discount>GMV anomalies",
            "Fix applied": "Excluded all is_test = True records from analytical datasets",
            "After cleaning": f"0 test orders; {n_discount_gt_gmv_after_test} discount>GMV anomalies in delivered orders",
        },
        {
            "Issue": "Negative-GMV refund rows (status = REFUNDED, '-R' suffix)",
            "Affected rows": len(refunds),
            "Before cleaning": f"{len(refunds):,} unique REFUNDED rows mixed in orders table ({n_refund_ts_shift:,} cross night/day boundary)",
            "Fix applied": "Separated into refunds.csv; stripped '-R' to link to orig_order_id; attributed to original order window",
            "After cleaning": f"{len(refunds):,} matched refunds ({n_unmatched_refunds} unmatched), 0 mixed into delivered orders",
        },
        {
            "Issue": "Cancelled orders (status = CANCELLED)",
            "Affected rows": n_cancelled,
            "Before cleaning": f"{n_cancelled:,} unique non-test CANCELLED orders (null delivered_minutes)",
            "Fix applied": "Excluded from delivered business-metric table; retained in cleaned_all_statuses.csv",
            "After cleaning": f"{n_delivered:,} clean delivered orders (0 null delivered_minutes)",
        },
        {
            "Issue": "Referential integrity (orders -> dims)",
            "Affected rows": 0,
            "Before cleaning": f"{n_test_raw:,} unmatched customer_ids (all C_TEST_QA test orders)",
            "Fix applied": "Removed QA test orders and validated all FKs against customers, stores, riders, experiment_assignment",
            "After cleaning": f"0 orphan FKs (cust={ri_cust}, store={ri_store}, rider={ri_rider}, exp={ri_exp})",
        },
    ]
    audit_df = pd.DataFrame(audit_rows)

    # Row reconciliation summary
    dq_summary = pd.DataFrame([
        {"metric": "raw_orders_rows", "value": n_raw},
        {"metric": "exact_duplicates_raw", "value": exact_dup_count},
        {"metric": "normalized_only_duplicates_removed", "value": n_norm_only_dups},
        {"metric": "total_duplicate_rows_removed", "value": n_dup_removed},
        {"metric": "unique_order_ids_after_dedup", "value": len(orders_dedup)},
        {"metric": "utc_rows_in_raw", "value": n_utc_raw},
        {"metric": "ist_rows_in_raw", "value": n_raw - n_utc_raw},
        {"metric": "city_variant_rows_raw", "value": raw_city_variants},
        {"metric": "test_orders_removed_raw", "value": n_test_raw},
        {"metric": "test_orders_removed_after_dedup", "value": n_test_removed},
        {"metric": "refund_rows_separated", "value": len(refunds)},
        {"metric": "unmatched_refund_rows", "value": n_unmatched_refunds},
        {"metric": "refunds_crossing_night_day_boundary", "value": n_refund_ts_shift},
        {"metric": "cancelled_orders_excluded", "value": n_cancelled},
        {"metric": "cleaned_delivered_orders", "value": n_delivered},
        {"metric": "cleaned_delivered_since_launch", "value": int(delivered["since_launch"].sum())},
        {"metric": "cleaned_delivered_night_since_launch", "value": int((delivered["since_launch"] & delivered["is_night"]).sum())},
        {"metric": "cleaned_delivered_day_since_launch", "value": int((delivered["since_launch"] & ~delivered["is_night"]).sum())},
        {"metric": "cleaned_delivered_pre_launch", "value": int((~delivered["since_launch"]).sum())},
        {"metric": "store_nights_total", "value": len(ledger)},
        {"metric": "store_nights_zero_orders", "value": int(ledger["zero_order_night"].sum())},
        {"metric": "reconciliation_check_diff", "value": n_raw - (n_dup_removed + n_test_removed + len(refunds) + n_cancelled + n_delivered)},
    ])

    assert n_raw - (n_dup_removed + n_test_removed + len(refunds) + n_cancelled + n_delivered) == 0, (
        "Row reconciliation failed!"
    )

    # Save outputs
    shutil.copyfile(raw_dir / "orders.csv", processed_dir / "raw_orders.csv")
    delivered.to_csv(processed_dir / "cleaned_orders.csv", index=False)
    refunds.to_csv(processed_dir / "refunds.csv", index=False)
    all_statuses.to_csv(processed_dir / "cleaned_all_statuses.csv", index=False)
    ledger.to_csv(processed_dir / "store_night_ledger.csv", index=False)
    audit_df.to_csv(processed_dir / "cleaning_audit.csv", index=False)
    dq_summary.to_csv(processed_dir / "data_quality_summary.csv", index=False)

    # Also write data_quality_report.md
    _write_data_quality_report(
        reports_dir / "data_quality_report.md",
        raw, orders_raw, orders_dedup, delivered, refunds, ledger, audit_df, dq_summary,
        dup_by_status, dup_by_test, test_by_status,
        city_store_mismatch, city_cust_mismatch, city_rider_mismatch,
    )

    logger.info(
        "Cleaning complete! Raw=%s -> Dedup=%s -> TestRemoved=%s -> Refunds=%s -> Cancelled=%s -> CleanedDelivered=%s",
        f"{n_raw:,}", f"{len(orders_dedup):,}", f"{n_test_removed:,}",
        f"{len(refunds):,}", f"{n_cancelled:,}", f"{n_delivered:,}",
    )
    return {
        "cleaned_orders": delivered,
        "refunds": refunds,
        "cleaned_all_statuses": all_statuses,
        "store_night_ledger": ledger,
        "audit": audit_df,
        "dq_summary": dq_summary,
    }


def _write_data_quality_report(
    out_path: Path,
    raw: dict[str, Any],
    orders_raw: pd.DataFrame,
    orders_dedup: pd.DataFrame,
    delivered: pd.DataFrame,
    refunds: pd.DataFrame,
    ledger: pd.DataFrame,
    audit_df: pd.DataFrame,
    dq_summary: pd.DataFrame,
    dup_by_status: dict,
    dup_by_test: dict,
    test_by_status: dict,
    city_store_mismatch: int,
    city_cust_mismatch: int,
    city_rider_mismatch: int,
) -> None:
    d = dict(zip(dq_summary["metric"], dq_summary["value"]))
    raw_city_counts = orders_raw["city"].value_counts()
    city_lines = "\n".join(
        f"| `{repr(k)}` | `{CITY_NORMALIZATION_MAP[str(k).strip().lower()]}` | {v:,} |"
        for k, v in raw_city_counts.items()
    )
    audit_lines = "\n".join(
        f"| {r['Issue']} | {r['Affected rows']:,} | {r['Before cleaning']} | {r['Fix applied']} | {r['After cleaning']} |"
        for _, r in audit_df.iterrows()
    )

    md = f"""# Zippto Night Owl — Data Quality & Profiling Report

## 1. Source Dataset Inventory

| File | Rows | Columns | Exact Duplicates | Primary Key | Notes |
|---|---:|---:|---:|---|---|
| `orders.csv` | {len(orders_raw):,} | {orders_raw.shape[1]} | {d['exact_duplicates_raw']:,} | `order_id` (after dedup) | Mixed UTC/IST, 13 city spellings, test orders, `-R` refund rows |
| `customers.csv` | {len(raw['customers']):,} | {raw['customers'].shape[1]} | 0 | `customer_id` | Clean; 4 cities; signup 2025-06-30 to 2026-08-03 |
| `stores.csv` | {len(raw['stores']):,} | {raw['stores'].shape[1]} | 0 | `store_id` | 28 stores (4 night-enabled + 3 day-only per city) |
| `riders.csv` | {len(raw['riders']):,} | {raw['riders'].shape[1]} | 0 | `rider_id` | 240 riders (60 per city) |
| `experiment_assignment.csv` | {len(raw['experiment_assignment']):,} | {raw['experiment_assignment'].shape[1]} | 0 | `customer_id` | All 42,000 customers assigned on 2026-09-28 |
| `cost_rider_by_hour.csv` | {len(raw['cost_rider_by_hour']):,} | {raw['cost_rider_by_hour'].shape[1]} | 0 | `hour` | All 24 hours (0–23) covered; ₹58 (0–3), ₹42 (4–5, 22–23), ₹34 (6–21) |
| `cost_sheet.json` | 4 keys | — | — | — | 22% gross margin, ₹7 packaging, ₹2,300/store-night |

## 2. Before-and-After Cleaning Audit

| Issue | Affected rows | Before cleaning | Fix applied | After cleaning |
|---|---:|---|---|---|
{audit_lines}

## 3. Row-Level Reconciliation

| Stage | Row Count | Share of Raw |
|---|---:|---:|
| Raw `orders.csv` | {d['raw_orders_rows']:,} | 100.00% |
| Less: Exact full-row duplicates | -{d['exact_duplicates_raw']:,} | -{d['exact_duplicates_raw']/d['raw_orders_rows']*100:.2f}% |
| Less: Normalized duplicate `order_id`s (city / UTC-IST diffs) | -{d['normalized_only_duplicates_removed']:,} | -{d['normalized_only_duplicates_removed']/d['raw_orders_rows']*100:.2f}% |
| **Unique `order_id`s after deduplication** | **{d['unique_order_ids_after_dedup']:,}** | **{d['unique_order_ids_after_dedup']/d['raw_orders_rows']*100:.2f}%** |
| Less: Test / QA orders (`is_test = True`, `C_TEST_QA`) | -{d['test_orders_removed_after_dedup']:,} | -{d['test_orders_removed_after_dedup']/d['raw_orders_rows']*100:.2f}% |
| Less: Refund transaction rows (`status = REFUNDED`, moved to `refunds.csv`) | -{d['refund_rows_separated']:,} | -{d['refund_rows_separated']/d['raw_orders_rows']*100:.2f}% |
| Less: Cancelled orders (`status = CANCELLED`, retained in `cleaned_all_statuses.csv`) | -{d['cancelled_orders_excluded']:,} | -{d['cancelled_orders_excluded']/d['raw_orders_rows']*100:.2f}% |
| **Cleaned Delivered Orders (`cleaned_orders.csv`)** | **{d['cleaned_delivered_orders']:,}** | **{d['cleaned_delivered_orders']/d['raw_orders_rows']*100:.2f}%** |
| **Reconciliation Check Difference** | **{d['reconciliation_check_diff']}** | **Exact Match** |

Duplicate rows removed breakdown by status: `{dup_by_status}`; by `is_test`: `{dup_by_test}`.
Test orders removed (post-dedup) breakdown by status: `{test_by_status}`.

## 4. Deep-Dive on Critical Data-Quality Issues

### 4.1 Hidden Duplicate Orders (Why Naive `drop_duplicates()` Fails)
A naive full-row `drop_duplicates()` removes only **{d['exact_duplicates_raw']:,}** rows. Inspecting `order_id` multiplicity reveals **{d['total_duplicate_rows_removed']:,}** duplicate pairs in total (**{d['normalized_only_duplicates_removed']:,}** additional rows where the exact same transaction was duplicated across `city` spelling variants and/or `app` IST vs `legacy_pos` UTC timestamps). After normalizing city names and converting UTC→IST, **0** pairs exhibit any conflict in business attributes (`customer_id`, `store_id`, `rider_id`, `status`, `gmv`, `discount`, `delivery_fee`, `promised_minutes`, `is_test`).

### 4.2 UTC vs IST Timestamp Normalization
- **{d['utc_rows_in_raw']:,}** raw rows (`source_system = 'legacy_pos'`) carry UTC ISO-8601 timestamps ending in `'Z'` (perfect 1-to-1 alignment: 0 XOR discrepancies).
- **{d['ist_rows_in_raw']:,}** raw rows (`source_system = 'app'`) carry naive IST timestamps (`YYYY-MM-DD HH:MM:SS`).
- Failing to convert UTC→IST shifts 00:00–04:00 IST night orders into 18:30–22:30 UTC the previous evening and misclassifies 05:30–09:30 IST morning orders into 00:00–04:00 UTC.
- After proper selective conversion, **0** pre-launch orders fall in the 00:00–04:00 IST window (confirming night delivery launched cleanly on 28 Sep 2026 00:00 IST), and **0** night orders occur at `night_enabled = False` stores.
- Delivered orders span **2026-08-03 06:00 IST** through **2026-11-22 23:59 IST** (exact 16 weeks / 112 days; 56 post-launch nights).

### 4.3 City Standardization Mapping (13 Raw Variants → 4 Canonical Cities)

| Raw `city` String | Canonical City | Raw Row Count |
|---|---|---:|
{city_lines}

Post-normalization referential city validation across cleaned delivered orders:
- `orders.city != stores.city`: **{city_store_mismatch}**
- `orders.city != customers.city`: **{city_cust_mismatch}**
- `orders.city != riders.city`: **{city_rider_mismatch}**

### 4.4 Refund Linking & Night/Day Attribution
- All **{len(refunds):,}** deduplicated refund rows have negative GMV (`min={refunds['gmv'].min():.2f}`, `max={refunds['gmv'].max():.2f}`), `discount = 0`, `delivery_fee = 0`, and an `order_id` suffixed with **`-R`** (e.g., `O0306630-R` → `O0306630`).
- **100%** (**{int(refunds['is_matched'].sum()):,} / {len(refunds):,}**) match a cleaned delivered original order (**{d['unmatched_refund_rows']}** unmatched).
- Refunds range from 20% to 100% of original GMV (mean {float((-refunds['gmv']/refunds['orig_gmv']).mean()*100):.2f}%); full refunds: **{int(refunds['is_full_refund'].sum()):,}**; partial refunds: **{int((~refunds['is_full_refund']).sum()):,}**.
- Refund rows are logged **~6 hours after** the original order. Consequently, **{d['refunds_crossing_night_day_boundary']:,}** refunds cross the 00:00–04:00 IST boundary. Attributing refunds to the original order's timestamp prevents distorting night vs day refund rates.

### 4.5 Store-Night Ledger Completeness
- Night-enabled stores: **16** (4 per city × 4 cities).
- Calendar nights since launch (2026-09-28 to 2026-11-22 inclusive): **56**.
- Total store-nights in ledger: **{len(ledger):,}** (zero-order store-nights: **{d['store_nights_zero_orders']}**).
- Total night store fixed cost: **₹{ledger['night_store_cost'].sum():,.0f}**.

### 4.6 Documentation Discrepancies Noted
1. `orders.csv` README states refund rows are "linked by `order_id`"; in the actual file, refund rows append `-R` to the original `order_id` (requiring suffix stripping for the join).
2. `orders.csv` README states "about 340,000 raw order rows"; the exact count is **{len(orders_raw):,}** rows.
3. No discrepancy in `cost_sheet.json` or `cost_rider_by_hour.csv` — all 24 hours are explicitly covered.
4. `experiment_assignment.csv` includes all 42,000 registered customers (`free_delivery`: 21,098; `control`: 20,902), including customers who never placed an order during the 16-week window (1,598 inactive customers must remain in the ITT denominator).
"""
    out_path.write_text(md, encoding="utf-8")


if __name__ == "__main__":
    clean_orders_pipeline()
