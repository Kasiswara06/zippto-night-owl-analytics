"""Feature engineering utilities for Zippto Night Owl."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.config import HOUR_BANDS, LAUNCH_TIMESTAMP_IST, NIGHT_END_HOUR_EXCL, NIGHT_START_HOUR


def assign_hour_band(hour_series: pd.Series) -> pd.Series:
    """Map integer IST hour (0-23) to standardized hour band label."""
    conditions = [
        (hour_series >= start) & (hour_series < end)
        for start, end, _ in HOUR_BANDS
    ]
    choices = [label for _, _, label in HOUR_BANDS]
    return pd.Series(
        np.select(conditions, choices, default="Unknown"),
        index=hour_series.index,
        dtype="object",
    )


def add_time_and_order_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add standardized IST time dimensions, night/day flag, week indices, and SLA flags."""
    out = df.copy()
    ts = pd.to_datetime(out["created_at_ist"])
    launch_naive = LAUNCH_TIMESTAMP_IST.tz_localize(None)

    out["order_date"] = ts.dt.date
    out["hour_ist"] = ts.dt.hour
    out["day_of_week"] = ts.dt.day_name()
    out["is_weekend"] = ts.dt.dayofweek >= 5
    out["is_night"] = (
        (out["hour_ist"] >= NIGHT_START_HOUR) & (out["hour_ist"] < NIGHT_END_HOUR_EXCL)
    )
    out["day_part"] = np.where(out["is_night"], "Night", "Day")
    out["since_launch"] = ts >= launch_naive
    out["period"] = np.where(out["since_launch"], "Post-Launch (W9-W16)", "Pre-Launch (W1-W8)")

    # Week 1 starts Monday 2026-08-03 00:00 IST
    week_origin = pd.Timestamp("2026-08-03 00:00:00")
    out["week_num"] = ((ts - week_origin).dt.days // 7) + 1
    out["week_label"] = "W" + out["week_num"].astype(str).str.zfill(2)
    out["post_launch_week"] = np.where(out["since_launch"], out["week_num"] - 8, 0)
    out["week_start_date"] = (week_origin + pd.to_timedelta((out["week_num"] - 1) * 7, unit="D")).dt.date

    out["hour_band"] = assign_hour_band(out["hour_ist"])

    # On-time SLA (delivered_minutes <= promised_minutes); NaN for cancelled
    if "delivered_minutes" in out.columns and "promised_minutes" in out.columns:
        out["is_on_time"] = np.where(
            out["delivered_minutes"].notna(),
            out["delivered_minutes"] <= out["promised_minutes"],
            np.nan,
        )
        out["delivery_delay_min"] = np.where(
            out["delivered_minutes"].notna(),
            out["delivered_minutes"] - out["promised_minutes"],
            np.nan,
        )
    return out
