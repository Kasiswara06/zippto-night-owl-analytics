# Zippto Night Owl — Validation & Reconciliation Report

**Overall Validation Status:** `ALL CHECKS PASSED`

> Note on SQL execution engine: `psql` (PostgreSQL server) is not installed in this local execution environment.
> Production PostgreSQL scripts reside in `sql/01_schema.sql` through `sql/06_customer_analysis.sql`.
> Independent SQL-vs-Python cross-verification below executed equivalent ANSI SQL queries in Python's built-in `sqlite3` engine over the exported tables.

## 1. Nine Structural & Financial Reconciliations

| Reconciliation Check | Status |
|---|---|
| 1. Raw rows = dups + test + refunds + cancelled + delivered | PASS |
| 2. Cleaned delivered orders have 0 duplicate order_ids | PASS |
| 3. 100% of refunds match cleaned delivered original orders | PASS |
| 4. City totals reconcile with overall post-launch totals | PASS |
| 5. Night + Day counts reconcile with total post-launch orders | PASS |
| 6. Financial components reconcile exactly to contribution margin | PASS |
| 7. Night store cost allocated reconciles with full store-night ledger | PASS |
| 8. Experiment groups reconcile with all 42,000 assigned users | PASS |
| 9. Python and SQL calculations agree on all 12 business questions | PASS |

## 2. Python vs SQL Cross-Verification (Q1–Q12)

| Check | Python Value | SQL Value | Abs Diff | Status |
|---|---:|---:|---:|---|
| Q1: Delivered orders (16w) | 316,981.0000 | 316,981.0000 | 0.000000 | PASS |
| Q2: Net GMV Bengaluru | 32,123,771.7400 | 32,123,771.7400 | 0.000000 | PASS |
| Q2: Net GMV Mumbai | 29,164,027.4900 | 29,164,027.4900 | 0.000000 | PASS |
| Q2: Net GMV Gurugram | 17,017,372.6600 | 17,017,372.6600 | 0.000000 | PASS |
| Q2: Net GMV Hyderabad | 16,815,852.5200 | 16,815,852.5200 | 0.000000 | PASS |
| Q3: Night share (%) | 16.8904 | 16.8904 | 0.000000 | PASS |
| Q4: Night AOV | 475.0760 | 475.0760 | 0.000000 | PASS |
| Q4: Day AOV | 575.3008 | 575.3008 | 0.000000 | PASS |
| Q5: Night On-time % | 80.3122 | 80.3122 | 0.000000 | PASS |
| Q5: Day On-time % | 66.5840 | 66.5840 | 0.000000 | PASS |
| Q6: Night CM/order | -21.5218 | -21.5218 | 0.000000 | PASS |
| Q6: Day CM/order | 97.1743 | 97.1743 | 0.000000 | PASS |
| Q7: Worst city CM/order | -52.1431 | -52.1431 | 0.000000 | PASS |
| Q8: Night repeat rate % | 85.7159 | 85.7159 | 0.000000 | PASS |
| Q9: Night refund rate % | 2.7188 | 2.7188 | 0.000000 | PASS |
| Q9: Day refund rate % | 1.8104 | 1.8104 | 0.000000 | PASS |
| Q10: Duplicate rows removed | 3,702.0000 | 3,702.0000 | 0.000000 | PASS |
| Q11: Raw UTC rows | 102,224.0000 | 102,224.0000 | 0.000000 | PASS |
| Q12: Free delivery rate | 0.7467 | 0.7467 | 0.000000 | PASS |
| Q12: Control rate | 0.6501 | 0.6501 | 0.000000 | PASS |

## 3. Additional Integrity Checks Verified

- Zero pre-launch orders classified as night (00:00–04:00 IST): **0**
- Zero night orders routed to `night_enabled = False` stores: **0**
- Zero orphan foreign keys (customers, stores, riders, experiment assignment).
- Zero city mismatches across orders, stores, customers, and riders.
- All 24 hourly rider-cost entries matched with zero missing rates.
- Complete store-night ledger: **896** rows (16 night-enabled stores × 56 nights; **0** zero-order nights).
- Financial reconciliation exact to `< 1e-4` INR per row.
