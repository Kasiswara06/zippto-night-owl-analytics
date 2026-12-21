# HOW AI HELPED AND HOW I VALIDATED IT

## 1. Where Generative AI Assisted
- **Modular Python architecture:** Scaffolding the separated `src/` pipeline (`data_loader`, `data_cleaning`, `feature_engineering`, `unit_economics`, `metrics`, `experiment_analysis`, `forecasting`, `ask_the_data`, `validation`).
- **PostgreSQL SQL scripts:** Authoring readable CTEs, window functions, indexing, and date-spine store-night ledger SQL in `sql/01_schema.sql` through `sql/06_customer_analysis.sql`.
- **Dashboard & reporting:** Accelerating Streamlit multi-page UI layout, Plotly/Matplotlib chart styling, and executive PDF formatting with `fpdf2`.
- **Statistical boilerplate:** Setting up vectorized bootstrap resampling, Benjamini-Hochberg FDR adjustment, and chronological holdout validation across four forecasting models.

## 2. Independent Validation Performed
- **Schema-first profiling before coding:** Every column, value distribution, timestamp suffix, city string, and foreign key was profiled via `src/data_profiler.py` before writing transformation logic.
- **Row-level reconciliation:** Verified `340,249 raw = 3,702 duplicates + 900 test + 10,005 refunds + 8,661 cancelled + 316,981 delivered` (difference = **0**).
- **SQL-vs-Python cross-verification:** Executed independent SQL equivalents of all 12 business questions in `sqlite3` against the analytical tables — **20/20 checks PASS** (`reports/validation_report.md`).
- **Financial invariants:** Verified component-level CM arithmetic to `< 1e-4` INR/row and exact match between allocated night store cost and the full 896-row store-night ledger (`₹20,60,800`).
- **Automated test suite:** Executed unit tests covering city normalization, midnight IST boundaries, refund linking, store-night ledger completeness, and ITT experiment denominators (`run_tests.py`).

## 3. Real Issues Caught & Corrected During Development
1. **Refund `order_id` mismatch (caught by initial profiling):** The dataset README states refunds are "linked by `order_id`." Initial join logic on raw `order_id` returned **0 matched refunds** across all 10,086 rows. Inspecting sample rows revealed refund records append a **`-R` suffix** (e.g., `O0306630-R` → `O0306630`) and are timestamped **~6 hours after** the delivered order. We stripped `-R` to join refunds, verified **100% match rate (10,005 / 10,005)**, and attributed refunds to the *original* order's night/day window rather than the refund timestamp.
2. **Hidden non-exact duplicates (caught by comparing full-row dedup vs `order_id` multiplicity):** A standard `orders.drop_duplicates()` removed only **1,133** rows. Checking `order_id.value_counts()` exposed **3,702** duplicate pairs — **2,569** extra rows masked by `city` spelling variations and/or `app` IST vs `legacy_pos` UTC timestamps. Normalizing city and timezone first and verifying 0 business-field conflicts caught all 3,702.
3. **Misleading `discount > gmv` check on raw rows (caught during profiling):** Flagging `discount > gmv` initially returned **10,128** non-test rows. Checking status showed those were all `REFUNDED` rows (`gmv < 0`, `discount = 0`), while the **163** genuine `DELIVERED` rows with `discount > gmv` were all `is_test = True` (`C_TEST_QA`). Filtering to `status == 'DELIVERED'` and `~is_test` confirmed **0** invalid discounts.
4. **Silent `Expand-Archive` failure on Windows PowerShell:** Initial extraction via `Expand-Archive` exited code 0 while writing zero files due to a console buffer `Write-Progress` error. Checking the directory listing caught it immediately, and we re-extracted cleanly using Python's `zipfile` module.
5. **SciPy zero-variance warning in experiment bootstrap:** Computing Welch's t-test on `delivery_fee` (`0.00` constant in free delivery vs `25.00` constant in control) triggered a `RuntimeWarning` in SciPy. We added an explicit deterministic zero-variance branch in `src/experiment_analysis.py`.
6. **Fixed-cost reallocation trap in A/B cash-impact bridge (caught during CFO memo verification):** Multiplying the allocated CM difference (`−₹19.17/user × 21,098 = −₹4.04 L`) overstated the savings of ending free delivery because fixed dark-store cost (`₹20.61 L`) does not shrink when one arm orders less. Reconciling against the full-city counterfactual showed the true incremental cash savings is **₹2.63 L** (matching `pre-store CM diff = −₹12.48/user`), giving the exact bridge **`−₹6.32 L + ₹2.63 L + ₹5.15 L = +₹1.47 L`**.

## 4. Decisions Requiring Human Analyst Judgment
- **Choosing `MODIFY` over `CONTINUE` or `DISCONTINUE`:** A mechanical reading of the negative headline CM (`−₹21.52/order`) says shut down; a naive reading of the pooled experiment lift (`+14.85%, p < 1e-10`) says double down. Human judgment synthesized the pre-store variable margin (`+₹48.71`), store-density dispersion across cities, Week-8 novelty decay (`−0.03%`), and strong repeat rate (`85.72%`).
- **Practical vs statistical significance:** Recognizing that the 2.95-day tenure difference (*p* = 0.0088) has negligible practical size (`SMD = −0.026`), and that statistical significance on order volume does not justify burning ₹19.17/user.
- **Refusing to overstate forecasting or observational cohorts:** Explicitly flagging that 8 post-launch weeks cannot capture annual seasonality and that night-vs-non-night cohort comparisons cannot prove causality.
