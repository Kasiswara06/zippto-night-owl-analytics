# Data Dictionary & Source Documentation — Zippto Night Owl

## Raw Source Files (`data/raw/`) — Preserved Unmodified
Extracted from `1797833337810-zippto_night_owl_v1.1.zip`.

| File | Rows | Key | Description |
|---|---:|---|---|
| `orders.csv` | 340,249 | `order_id` (post-dedup) | Raw 16-week order ledger (2026-08-03 to 2026-11-22 IST); contains duplicates, 13 city spellings, mixed UTC/IST timestamps, QA test orders, and `-R` refund rows. |
| `customers.csv` | 42,000 | `customer_id` | Registered customers across 4 cities with `signup_date`. |
| `stores.csv` | 28 | `store_id` | 7 stores per city (4 `night_enabled = True`, 3 `False`). |
| `riders.csv` | 240 | `rider_id` | 60 riders per city. |
| `experiment_assignment.csv` | 42,000 | `customer_id` | `free_delivery` (21,098) vs `control` (20,902), all assigned `2026-09-28`. |
| `cost_rider_by_hour.csv` | 24 | `hour` (0–23) | Rider cost per delivered order by IST hour (₹58 night, ₹42 shoulder, ₹34 day). |
| `cost_sheet.json` | — | — | `gross_margin_on_goods = 0.22`, `packaging_cost_per_order = 7.0`, `night_store_cost_per_store_per_night_inr = 2300.0`. |

## Processed Analytical Files (`data/processed/`)
| File | Rows | Description |
|---|---:|---|
| `raw_orders.csv` | 340,249 | Exact untouched copy of raw `orders.csv` for reproducibility. |
| `cleaned_orders.csv` | 316,981 | Deduplicated, non-test, `DELIVERED` orders standardized to IST, canonical city names, linked refunds, experiment arm, and full unit economics. |
| `cleaned_all_statuses.csv` | 325,642 | Non-test deduplicated `DELIVERED` + `CANCELLED` orders (supports status filter). |
| `refunds.csv` | 10,005 | Deduplicated non-test `REFUNDED` rows linked to original `order_id` (`-R` stripped). |
| `store_night_ledger.csv` | 896 | Complete 16 night-enabled stores × 56 post-launch nights ledger (incl. zero-order check). |
| `cleaning_audit.csv` | 8 | Before-and-after cleaning audit table. |
| `data_quality_summary.csv` | 22 | Exact row-level reconciliation counts. |
| `key_metrics.json` | — | Serialized answers for Q1–Q12, novelty summary, and forecast winner. |
| `ue_*.csv`, `exp_*.csv`, `cohort_*.csv`, `forecast_*.csv` | — | Pre-aggregated analytical outputs for dashboard & reporting. |
