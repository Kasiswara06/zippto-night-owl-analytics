"""Runtime dynamic schema discovery layer for Zippto Night Owl datasets.

Inspects actual loaded DataFrames / processed artifacts so Ask the Data
always knows real tables, columns, dtypes, keys, relationships, row counts,
null counts, and date boundaries — never assuming nonexistent fields.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import pandas as pd

from src.config import PROCESSED_DIR, RAW_DIR


TABLE_RELATIONSHIPS: list[dict[str, str]] = [
    {"left": "orders_cleaned.customer_id", "right": "customers.customer_id", "cardinality": "N:1"},
    {"left": "orders_cleaned.customer_id", "right": "experiment_assignment.customer_id", "cardinality": "N:1"},
    {"left": "orders_cleaned.store_id", "right": "stores.store_id", "cardinality": "N:1"},
    {"left": "orders_cleaned.rider_id", "right": "riders.rider_id", "cardinality": "N:1"},
    {"left": "orders_cleaned.store_id + order_date", "right": "store_night_costs.store_id + order_date", "cardinality": "N:1"},
    {"left": "refunds.orig_order_id", "right": "orders_cleaned.order_id", "cardinality": "N:1 (aggregated before join to prevent double-counting)"},
]

PRIMARY_KEYS: dict[str, str] = {
    "orders_cleaned": "order_id",
    "customers": "customer_id",
    "stores": "store_id",
    "riders": "rider_id",
    "experiment_assignment": "customer_id",
    "store_night_costs": "(store_id, order_date)",
    "refunds": "refund_order_id",
}


@dataclass
class TableSchema:
    name: str
    rows: int
    columns: list[dict[str, Any]]
    primary_key: str
    date_range: str | None = None


def discover_runtime_schema(
    cleaned_orders: pd.DataFrame,
    experiment_assignment: pd.DataFrame | None = None,
    store_night_ledger: pd.DataFrame | None = None,
    refunds: pd.DataFrame | None = None,
) -> dict[str, TableSchema]:
    """Inspect real in-memory tables and return structured schema catalog."""
    tables: dict[str, pd.DataFrame] = {"orders_cleaned": cleaned_orders}
    if experiment_assignment is not None:
        tables["experiment_assignment"] = experiment_assignment
    if store_night_ledger is not None:
        tables["store_night_costs"] = store_night_ledger
    if refunds is not None:
        tables["refunds"] = refunds

    schemas: dict[str, TableSchema] = {}
    for name, df in tables.items():
        cols = [
            {
                "column": c,
                "dtype": str(df[c].dtype),
                "nulls": int(df[c].isna().sum()),
            }
            for c in df.columns
        ]
        date_range = None
        if "order_date" in df.columns and len(df) > 0:
            date_range = f"{df['order_date'].min()} to {df['order_date'].max()}"
        elif "assigned_at" in df.columns and len(df) > 0:
            date_range = f"{df['assigned_at'].min()} to {df['assigned_at'].max()}"
        schemas[name] = TableSchema(
            name=name,
            rows=len(df),
            columns=cols,
            primary_key=PRIMARY_KEYS.get(name, "unknown"),
            date_range=date_range,
        )
    return schemas


def build_schema_summary_df(schemas: dict[str, TableSchema]) -> pd.DataFrame:
    """Return compact table summary for UI / schema-discovery queries."""
    rows = [
        {
            "table": s.name,
            "rows": s.rows,
            "columns": len(s.columns),
            "primary_key": s.primary_key,
            "date_range": s.date_range or "Dimension table",
        }
        for s in schemas.values()
    ]
    return pd.DataFrame(rows)


def build_schema_prompt_context(schemas: dict[str, TableSchema]) -> str:
    """Compact factual schema summary for grounding optional LLM planning."""
    lines = []
    for s in schemas.values():
        col_names = ", ".join(c["column"] for c in s.columns[:25])
        suffix = f" (+{len(s.columns) - 25} more)" if len(s.columns) > 25 else ""
        lines.append(f"- {s.name} ({s.rows:,} rows, PK={s.primary_key}): {col_names}{suffix}")
    return "\n".join(lines)
