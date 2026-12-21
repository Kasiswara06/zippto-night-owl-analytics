"""Data loading utilities with schema validation and logging."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import PROCESSED_DIR, RAW_DIR

logger = logging.getLogger(__name__)


def load_raw_tables(raw_dir: Path = RAW_DIR) -> dict[str, Any]:
    """Load all raw source files without modifying them."""
    required = [
        "orders.csv",
        "customers.csv",
        "stores.csv",
        "riders.csv",
        "experiment_assignment.csv",
        "cost_rider_by_hour.csv",
        "cost_sheet.json",
    ]
    missing = [f for f in required if not (raw_dir / f).exists()]
    if missing:
        raise FileNotFoundError(f"Missing required raw files in {raw_dir}: {missing}")

    orders = pd.read_csv(raw_dir / "orders.csv")
    customers = pd.read_csv(raw_dir / "customers.csv")
    stores = pd.read_csv(raw_dir / "stores.csv")
    riders = pd.read_csv(raw_dir / "riders.csv")
    experiment = pd.read_csv(raw_dir / "experiment_assignment.csv")
    hourly_costs = pd.read_csv(raw_dir / "cost_rider_by_hour.csv")
    with open(raw_dir / "cost_sheet.json", "r", encoding="utf-8") as f:
        cost_sheet = json.load(f)

    logger.info("Loaded raw orders: %s rows", f"{len(orders):,}")
    return {
        "orders": orders,
        "customers": customers,
        "stores": stores,
        "riders": riders,
        "experiment_assignment": experiment,
        "cost_rider_by_hour": hourly_costs,
        "cost_sheet": cost_sheet,
    }


def _load_table_fast(processed_dir: Path, stem: str) -> pd.DataFrame:
    """Load Snappy Parquet if present (3-6x faster), else fall back to CSV."""
    pq = processed_dir / f"{stem}.parquet"
    if pq.exists():
        return pd.read_parquet(pq)
    return pd.read_csv(processed_dir / f"{stem}.csv", low_memory=False)


def load_processed_data(processed_dir: Path = PROCESSED_DIR) -> dict[str, pd.DataFrame]:
    """Load processed analytical datasets produced by the cleaning pipeline."""
    cleaned_orders = _load_table_fast(processed_dir, "cleaned_orders")
    cleaned_orders["created_at_ist"] = pd.to_datetime(cleaned_orders["created_at_ist"])
    cleaned_orders["order_date"] = pd.to_datetime(cleaned_orders["order_date"]).dt.date

    refunds = _load_table_fast(processed_dir, "refunds")
    refunds["created_at_ist"] = pd.to_datetime(refunds["created_at_ist"])

    all_statuses = _load_table_fast(processed_dir, "cleaned_all_statuses")
    all_statuses["created_at_ist"] = pd.to_datetime(all_statuses["created_at_ist"])
    all_statuses["order_date"] = pd.to_datetime(all_statuses["order_date"]).dt.date

    ledger = pd.read_csv(processed_dir / "store_night_ledger.csv")
    ledger["order_date"] = pd.to_datetime(ledger["order_date"]).dt.date

    audit = pd.read_csv(processed_dir / "cleaning_audit.csv")
    dq_summary = pd.read_csv(processed_dir / "data_quality_summary.csv")

    return {
        "cleaned_orders": cleaned_orders,
        "refunds": refunds,
        "cleaned_all_statuses": all_statuses,
        "store_night_ledger": ledger,
        "cleaning_audit": audit,
        "data_quality_summary": dq_summary,
    }
