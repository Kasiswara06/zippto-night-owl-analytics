# Zippto Night Owl — Data Quality & Profiling Report

## 1. Source Dataset Inventory

| File | Rows | Columns | Exact Duplicates | Primary Key | Notes |
|---|---:|---:|---:|---|---|
| `orders.csv` | 340,249 | 15 | 1,133 | `order_id` (after dedup) | Mixed UTC/IST, 13 city spellings, test orders, `-R` refund rows |
| `customers.csv` | 42,000 | 3 | 0 | `customer_id` | Clean; 4 cities; signup 2025-06-30 to 2026-08-03 |
| `stores.csv` | 28 | 3 | 0 | `store_id` | 28 stores (4 night-enabled + 3 day-only per city) |
| `riders.csv` | 240 | 2 | 0 | `rider_id` | 240 riders (60 per city) |
| `experiment_assignment.csv` | 42,000 | 3 | 0 | `customer_id` | All 42,000 customers assigned on 2026-09-28 |
| `cost_rider_by_hour.csv` | 24 | 2 | 0 | `hour` | All 24 hours (0–23) covered; ₹58 (0–3), ₹42 (4–5, 22–23), ₹34 (6–21) |
| `cost_sheet.json` | 4 keys | — | — | — | 22% gross margin, ₹7 packaging, ₹2,300/store-night |

## 2. Before-and-After Cleaning Audit

| Issue | Affected rows | Before cleaning | Fix applied | After cleaning |
|---|---:|---|---|---|
| Exact full-row duplicate records | 1,133 | 340,249 total raw rows (incl. 1,133 exact copies) | Deduplicated by order_id keeping native IST 'app' record over 'legacy_pos' | 0 exact duplicate rows |
| Normalized duplicate order_ids (city spelling & UTC/IST) | 2,569 | 3,702 total duplicate order_id rows (2,569 hidden by format diffs) | Normalized city & UTC->IST first, verified 0 business-field conflicts, then deduplicated on order_id | 336,547 unique order_ids (0 duplicate order_ids) |
| City spelling, casing, and whitespace variants | 102,359 | 13 distinct city strings (e.g., 'Bombay', 'BLR', 'bengaluru ', 'Hyd') | Trimmed whitespace, lowercased, and mapped via documented 9->4 dictionary | 4 canonical cities; 0 store/customer/rider city mismatches |
| Mixed UTC and IST timestamps | 102,224 | 102,224 'legacy_pos' rows in UTC ('Z'), 238,025 'app' rows in naive IST | Converted only UTC ('legacy_pos' / 'Z') rows to Asia/Kolkata (+05:30); left IST rows unchanged | 100% timestamps standardized to IST (0 unparseable) |
| Test / QA orders (is_test = True, C_TEST_QA) | 900 | 917 raw test rows (900 unique after dedup); caused 163 discount>GMV anomalies | Excluded all is_test = True records from analytical datasets | 0 test orders; 0 discount>GMV anomalies in delivered orders |
| Negative-GMV refund rows (status = REFUNDED, '-R' suffix) | 10,005 | 10,005 unique REFUNDED rows mixed in orders table (4,303 cross night/day boundary) | Separated into refunds.csv; stripped '-R' to link to orig_order_id; attributed to original order window | 10,005 matched refunds (0 unmatched), 0 mixed into delivered orders |
| Cancelled orders (status = CANCELLED) | 8,661 | 8,661 unique non-test CANCELLED orders (null delivered_minutes) | Excluded from delivered business-metric table; retained in cleaned_all_statuses.csv | 316,981 clean delivered orders (0 null delivered_minutes) |
| Referential integrity (orders -> dims) | 0 | 917 unmatched customer_ids (all C_TEST_QA test orders) | Removed QA test orders and validated all FKs against customers, stores, riders, experiment_assignment | 0 orphan FKs (cust=0, store=0, rider=0, exp=0) |

## 3. Row-Level Reconciliation

| Stage | Row Count | Share of Raw |
|---|---:|---:|
| Raw `orders.csv` | 340,249 | 100.00% |
| Less: Exact full-row duplicates | -1,133 | -0.33% |
| Less: Normalized duplicate `order_id`s (city / UTC-IST diffs) | -2,569 | -0.76% |
| **Unique `order_id`s after deduplication** | **336,547** | **98.91%** |
| Less: Test / QA orders (`is_test = True`, `C_TEST_QA`) | -900 | -0.26% |
| Less: Refund transaction rows (`status = REFUNDED`, moved to `refunds.csv`) | -10,005 | -2.94% |
| Less: Cancelled orders (`status = CANCELLED`, retained in `cleaned_all_statuses.csv`) | -8,661 | -2.55% |
| **Cleaned Delivered Orders (`cleaned_orders.csv`)** | **316,981** | **93.16%** |
| **Reconciliation Check Difference** | **0** | **Exact Match** |

Duplicate rows removed breakdown by status: `{'DELIVERED': 3477, 'REFUNDED': 123, 'CANCELLED': 102}`; by `is_test`: `{False: 3685, True: 17}`.
Test orders removed (post-dedup) breakdown by status: `{'DELIVERED': 870, 'CANCELLED': 30}`.

## 4. Deep-Dive on Critical Data-Quality Issues

### 4.1 Hidden Duplicate Orders (Why Naive `drop_duplicates()` Fails)
A naive full-row `drop_duplicates()` removes only **1,133** rows. Inspecting `order_id` multiplicity reveals **3,702** duplicate pairs in total (**2,569** additional rows where the exact same transaction was duplicated across `city` spelling variants and/or `app` IST vs `legacy_pos` UTC timestamps). After normalizing city names and converting UTC→IST, **0** pairs exhibit any conflict in business attributes (`customer_id`, `store_id`, `rider_id`, `status`, `gmv`, `discount`, `delivery_fee`, `promised_minutes`, `is_test`).

### 4.2 UTC vs IST Timestamp Normalization
- **102,224** raw rows (`source_system = 'legacy_pos'`) carry UTC ISO-8601 timestamps ending in `'Z'` (perfect 1-to-1 alignment: 0 XOR discrepancies).
- **238,025** raw rows (`source_system = 'app'`) carry naive IST timestamps (`YYYY-MM-DD HH:MM:SS`).
- Failing to convert UTC→IST shifts 00:00–04:00 IST night orders into 18:30–22:30 UTC the previous evening and misclassifies 05:30–09:30 IST morning orders into 00:00–04:00 UTC.
- After proper selective conversion, **0** pre-launch orders fall in the 00:00–04:00 IST window (confirming night delivery launched cleanly on 28 Sep 2026 00:00 IST), and **0** night orders occur at `night_enabled = False` stores.
- Delivered orders span **2026-08-03 06:00 IST** through **2026-11-22 23:59 IST** (exact 16 weeks / 112 days; 56 post-launch nights).

### 4.3 City Standardization Mapping (13 Raw Variants → 4 Canonical Cities)

| Raw `city` String | Canonical City | Raw Row Count |
|---|---|---:|
| `'Bengaluru'` | `Bengaluru` | 80,300 |
| `'Mumbai'` | `Mumbai` | 72,839 |
| `'Gurugram'` | `Gurugram` | 42,640 |
| `'Hyderabad'` | `Hyderabad` | 42,111 |
| `'Bombay'` | `Mumbai` | 15,687 |
| `'mumbai'` | `Mumbai` | 15,577 |
| `'bengaluru '` | `Bengaluru` | 11,624 |
| `'Bangalore'` | `Bengaluru` | 11,578 |
| `'BLR'` | `Bengaluru` | 11,501 |
| `'Gurgaon'` | `Gurugram` | 9,228 |
| `'gurugram'` | `Gurugram` | 9,088 |
| `'hyderabad '` | `Hyderabad` | 9,041 |
| `'Hyd'` | `Hyderabad` | 9,035 |

Post-normalization referential city validation across cleaned delivered orders:
- `orders.city != stores.city`: **0**
- `orders.city != customers.city`: **0**
- `orders.city != riders.city`: **0**

### 4.4 Refund Linking & Night/Day Attribution
- All **10,005** deduplicated refund rows have negative GMV (`min=-3166.67`, `max=-24.55`), `discount = 0`, `delivery_fee = 0`, and an `order_id` suffixed with **`-R`** (e.g., `O0306630-R` → `O0306630`).
- **100%** (**10,005 / 10,005**) match a cleaned delivered original order (**0** unmatched).
- Refunds range from 20% to 100% of original GMV (mean 60.01%); full refunds: **66**; partial refunds: **9,939**.
- Refund rows are logged **~6 hours after** the original order. Consequently, **4,303** refunds cross the 00:00–04:00 IST boundary. Attributing refunds to the original order's timestamp prevents distorting night vs day refund rates.

### 4.5 Store-Night Ledger Completeness
- Night-enabled stores: **16** (4 per city × 4 cities).
- Calendar nights since launch (2026-09-28 to 2026-11-22 inclusive): **56**.
- Total store-nights in ledger: **896** (zero-order store-nights: **0**).
- Total night store fixed cost: **₹2,060,800**.

### 4.6 Documentation Discrepancies Noted
1. `orders.csv` README states refund rows are "linked by `order_id`"; in the actual file, refund rows append `-R` to the original `order_id` (requiring suffix stripping for the join).
2. `orders.csv` README states "about 340,000 raw order rows"; the exact count is **340,249** rows.
3. No discrepancy in `cost_sheet.json` or `cost_rider_by_hour.csv` — all 24 hours are explicitly covered.
4. `experiment_assignment.csv` includes all 42,000 registered customers (`free_delivery`: 21,098; `control`: 20,902), including customers who never placed an order during the 16-week window (1,598 inactive customers must remain in the ITT denominator).
