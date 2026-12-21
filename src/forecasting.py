"""Four-week night demand forecasting with chronological validation."""
from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error
from statsmodels.tsa.holtwinters import SimpleExpSmoothing, ExponentialSmoothing


def _compute_metrics(actual: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    mae = float(mean_absolute_error(actual, pred))
    rmse = float(np.sqrt(mean_squared_error(actual, pred)))
    mape = float(np.mean(np.abs((actual - pred) / np.where(actual == 0, np.nan, actual))) * 100)
    return {"MAE": mae, "RMSE": rmse, "MAPE_pct": mape}


def forecast_night_demand(cleaned_orders: pd.DataFrame, horizon: int = 4) -> dict[str, Any]:
    """Forecast next 4 weeks of night orders using chronological validation.

    With 8 post-launch weeks (W09-W16), uses chronological holdout:
      - Training: first 6 weeks (W09-W14)
      - Validation: last 2 weeks (W15-W16)
    Also evaluates daily-aggregated weekly view for richer context & transparent limitations.
    """
    night = cleaned_orders.loc[cleaned_orders["since_launch"] & cleaned_orders["is_night"]].copy()
    weekly = (
        night.groupby(["week_num", "week_label", "week_start_date"], as_index=False)
        .agg(night_orders=("order_id", "count"), night_gmv=("gmv", "sum"))
        .sort_values("week_num")
        .reset_index(drop=True)
    )
    weekly["week_start_date"] = pd.to_datetime(weekly["week_start_date"])
    y = weekly["night_orders"].to_numpy(dtype=float)

    # Chronological train/validation split (6 train / 2 val)
    split_idx = len(y) - 2
    y_train, y_val = y[:split_idx], y[split_idx:]
    val_weeks = weekly.iloc[split_idx:]["week_label"].tolist()

    def _fit_predict(series: np.ndarray, h: int, model_name: str) -> tuple[np.ndarray, float]:
        if model_name == "Seasonal Naive (Last Week)":
            preds = np.repeat(series[-1], h)
            resid_std = float(np.std(np.diff(series), ddof=1)) if len(series) > 2 else float(series.std())
            return preds, resid_std
        elif model_name == "Moving Average (3-week)":
            window = min(3, len(series))
            ma_val = float(np.mean(series[-window:]))
            preds = np.repeat(ma_val, h)
            # In-sample 1-step MA residuals
            resids = [series[i] - np.mean(series[max(0, i - window):i]) for i in range(window, len(series))]
            resid_std = float(np.std(resids, ddof=1)) if len(resids) > 1 else float(np.std(series, ddof=1))
            return preds, resid_std
        elif model_name == "Simple Exponential Smoothing":
            fit = SimpleExpSmoothing(series, initialization_method="estimated").fit(optimized=True)
            preds = np.asarray(fit.forecast(h), dtype=float)
            resid_std = float(np.std(fit.resid, ddof=1))
            return preds, resid_std
        elif model_name == "Holt Linear Trend (Damped)":
            fit = ExponentialSmoothing(
                series, trend="add", damped_trend=True, initialization_method="estimated"
            ).fit(optimized=True)
            preds = np.asarray(fit.forecast(h), dtype=float)
            resid_std = float(np.std(fit.resid, ddof=1))
            return preds, resid_std
        else:
            raise ValueError(f"Unknown model: {model_name}")

    models = [
        "Seasonal Naive (Last Week)",
        "Moving Average (3-week)",
        "Simple Exponential Smoothing",
        "Holt Linear Trend (Damped)",
    ]

    comparison_rows = []
    val_preds = {}
    for m in models:
        try:
            preds, rstd = _fit_predict(y_train, len(y_val), m)
            metrics = _compute_metrics(y_val, preds)
            comparison_rows.append({"model": m, **metrics})
            val_preds[m] = preds
        except Exception as exc:
            comparison_rows.append({"model": m, "MAE": np.nan, "RMSE": np.nan, "MAPE_pct": np.nan, "error": str(exc)})

    comparison_df = pd.DataFrame(comparison_rows).sort_values("RMSE").reset_index(drop=True)
    best_model = str(comparison_df.iloc[0]["model"])

    # Refit best model (and all models for overlay) on all 8 weeks for 4-week forecast
    full_preds, resid_std = _fit_predict(y, horizon, best_model)
    last_week_num = int(weekly["week_num"].iloc[-1])
    last_start = weekly["week_start_date"].iloc[-1]

    # Prediction intervals expand with sqrt(h)
    steps = np.arange(1, horizon + 1, dtype=float)
    half_80 = 1.2816 * resid_std * np.sqrt(steps)
    half_95 = 1.9600 * resid_std * np.sqrt(steps)

    forecast_df = pd.DataFrame({
        "week_num": [last_week_num + i for i in range(1, horizon + 1)],
        "week_label": [f"W{last_week_num + i:02d} (F+{i})" for i in range(1, horizon + 1)],
        "week_start_date": [last_start + pd.Timedelta(days=7 * i) for i in range(1, horizon + 1)],
        "forecast_orders": full_preds.round(1),
        "lower_80": np.maximum(0, full_preds - half_80).round(1),
        "upper_80": (full_preds + half_80).round(1),
        "lower_95": np.maximum(0, full_preds - half_95).round(1),
        "upper_95": (full_preds + half_95).round(1),
    })

    # Validation detail dataframe
    val_detail_rows = []
    for i, wlabel in enumerate(val_weeks):
        row = {"week_label": wlabel, "actual": float(y_val[i])}
        for m, vp in val_preds.items():
            row[m] = round(float(vp[i]), 1)
        val_detail_rows.append(row)
    val_detail_df = pd.DataFrame(val_detail_rows)

    # Secondary check: daily night-orders series (56 days, strong day-of-week seasonality)
    daily = (
        night.groupby("order_date", as_index=False)
        .agg(night_orders=("order_id", "count"))
        .sort_values("order_date")
    )
    daily["order_date"] = pd.to_datetime(daily["order_date"])
    daily_y = daily["night_orders"].to_numpy(dtype=float)
    daily_hw = ExponentialSmoothing(
        daily_y, trend="add", damped_trend=True, seasonal="add", seasonal_periods=7,
        initialization_method="estimated",
    ).fit(optimized=True)
    daily_fc = np.asarray(daily_hw.forecast(28), dtype=float)
    daily_weekly_sum = [float(daily_fc[i*7:(i+1)*7].sum()) for i in range(4)]
    forecast_df["daily_hw_weekly_sum"] = [round(v, 1) for v in daily_weekly_sum]

    return {
        "weekly_history": weekly,
        "daily_history": daily,
        "comparison": comparison_df,
        "best_model": best_model,
        "validation_detail": val_detail_df,
        "forecast": forecast_df,
        "train_weeks": weekly.iloc[:split_idx]["week_label"].tolist(),
        "val_weeks": val_weeks,
        "residual_std": float(resid_std),
        "limitations": [
            "Only 8 post-launch weeks (W09–W16) are available; yearly/monthly seasonality cannot be estimated.",
            "Validation uses a 2-week chronological holdout (W15–W16), so small differences in RMSE should be interpreted cautiously.",
            "Forecasts assume current pricing, store count (16 night-enabled stores), and free-delivery experiment mix remain unchanged.",
            "External shocks (festivals, weather, competitor promotions, or ending free delivery) are not modeled.",
        ],
    }
