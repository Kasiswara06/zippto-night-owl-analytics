"""Export large processed CSV datasets to Snappy-compressed Parquet for fast, deployment-safe loading."""
from __future__ import annotations

import time
from pathlib import Path
import pandas as pd

from src.config import PROCESSED_DIR


def export_parquet(processed_dir: Path = PROCESSED_DIR) -> list[dict]:
    """Convert large processed CSVs to Parquet and report size/speed gains."""
    targets = [
        ("cleaned_orders.csv", "cleaned_orders.parquet"),
        ("cleaned_all_statuses.csv", "cleaned_all_statuses.parquet"),
        ("refunds.csv", "refunds.parquet"),
    ]
    results = []
    for csv_name, pq_name in targets:
        csv_path = processed_dir / csv_name
        pq_path = processed_dir / pq_name
        if not csv_path.exists():
            continue
        t0 = time.perf_counter()
        df = pd.read_csv(csv_path, low_memory=False)
        for col in ("created_at_ist", "order_date", "week_start_date", "signup_date", "assigned_at"):
            if col in df.columns:
                df[col] = pd.to_datetime(df[col], errors="coerce")
        csv_read_s = time.perf_counter() - t0
        df.to_parquet(pq_path, index=False, compression="snappy")

        t1 = time.perf_counter()
        _ = pd.read_parquet(pq_path)
        pq_read_s = time.perf_counter() - t1

        csv_mb = csv_path.stat().st_size / (1024 * 1024)
        pq_mb = pq_path.stat().st_size / (1024 * 1024)
        results.append({
            "file": pq_name,
            "rows": len(df),
            "csv_mb": round(csv_mb, 2),
            "parquet_mb": round(pq_mb, 2),
            "reduction_pct": round((1 - pq_mb / csv_mb) * 100, 1) if csv_mb else 0.0,
            "csv_read_s": round(csv_read_s, 2),
            "parquet_read_s": round(pq_read_s, 2),
        })
        print(f"{pq_name}: {csv_mb:.1f} MB -> {pq_mb:.1f} MB ({(1-pq_mb/csv_mb)*100:.1f}% smaller) | read: {csv_read_s:.2f}s -> {pq_read_s:.2f}s")
    return results


if __name__ == "__main__":
    export_parquet()
