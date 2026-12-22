# Zippto Night Owl Analytics — Final Evaluation Excellence Audit Report

**Audit Date:** 22 December 2026  
**Scope:** Independent evidence-based audit against the 100 core + 30 bonus rubric categories.  
**Note:** No score guarantee is claimed; every item below maps directly to verified files, test executions, and calculated dataset outputs.

---

## 1. Root-Cause Findings & Fixes Applied in This Audit

| # | Area | Root Cause Found | Fix Applied | Evidence |
|---|---|---|---|---|
| 1 | **Page 4 (Customer Analytics)** | City penetration chart (`bundle["city_cust"]`), cohort table (`bundle["cohort_summary"]`), and weekly cohort chart (`bundle["cohort_weekly"]`) were static full-dataset CSVs ignoring sidebar City & Date Range filters. | Dynamically filtered `city_cust` and `cohort_weekly` and recomputed live `cohort_live` from `df_all` + `customers` inside `dashboard/pages/p4_customer_analytics.py`. | `AppTest`: `FILTERED P4 OK (Mumbai only)` |
| 2 | **Page 6 (Demand Forecasting)** | Multiselect `city_scope` kept stale widget state if sidebar `cities` changed; empty night-order selections could fail. | Added sidebar-keyed widget sync (`key=f"fc_cities_..."`) and explicit empty-selection guard in `dashboard/pages/p6_demand_forecasting.py`. | `AppTest`: `PAGE OK: 6. Demand Forecasting` |
| 3 | **Ask the Data (`answer_generator.py`)** | Percentage comparisons displayed `"diff: 0.91%"` (ambiguous vs relative `+50.28%`), and sign-flip profitability comparisons showed misleading `"+551.53%"`. | Formatted percentage-metric diffs as **`pp`** (`0.91 pp`) and omitted misleading `%` ratios when comparing positive vs negative margins in `src/nlq/answer_generator.py`. | `test_night_vs_day_refund_rate_formula_and_nlq` PASS |
| 4 | **Page 5 (Experiment Analytics)** | Lacked explicit zero-contamination verification note and city-level experiment breakdown. | Added contamination audit findings and filtered City-Level Experiment Breakdown table + CSV export (`bonus_city_experiment.csv`). | `test_experiment_zero_contamination` PASS |
| 5 | **Page 3 (Unit Economics)** | Lacked break-even sensitivity matrix, night rider/store operational efficiency, and pre- vs post-launch daytime cannibalization check. | Added `src/bonus_analysis.py` generating reproducible CSVs and surfaced all three analytical tables on Page 3. | `test_12_answers_and_bonus_tables_regression` PASS |

*(Also preserved the prior fix for Page 7's `Apply sidebar City & Date Range filters` checkbox, re-verified live inside this audit via `AppTest`.)*

---

## 2. Rubric Checklist Mapping to Verified Evidence

### 1. Data Quality (12 marks)
- **Artifacts:** `src/data_cleaning.py`, `reports/data_quality_report.md`, `data/processed/cleaning_audit.csv`, `data/processed/data_quality_summary.csv`, `tests/test_cleaning.py`.
- **Verified checks:** `340,249 raw = 3,702 duplicates (1,133 exact + 2,569 hidden normalized) + 900 test + 10,005 refunds ('-R' matched 100%) + 8,661 cancelled + 316,981 delivered` (`diff = 0`). Selective UTC→IST conversion verified on all `102,224` `legacy_pos` (`'Z'`) rows; 13 raw city spellings mapped to 4 canonical cities with 0 FK/city mismatches.
- **Test evidence:** `test_normalize_city_variants`, `test_utc_to_ist_selective_conversion`, `test_cleaned_dataset_integrity` — **all PASS**.

### 2. Unit Economics (18 marks)
- **Artifacts:** `src/unit_economics.py`, `sql/04_unit_economics.sql`, `dashboard/pages/p3_unit_economics.py`, `data/processed/store_night_ledger.csv` (896 store-nights = 16 × 56, `₹20,60,800`).
- **Verified reconciliation:**
  - Night CM/order (pre-store): **`+₹48.71`** | Fixed store cost allocated: **`−₹70.23`** | Night CM/order (fully loaded): **`−₹21.52`** (total **`−₹6,31,513`**).
  - Day CM/order (post-launch): **`+₹97.17`** (total **`+₹1,40,30,314`**).
  - **Pre-Launch vs Post-Launch Daytime (No Cannibalization):** Pre-launch (`W01–W08`): `143,255` orders, `₹576.79` AOV, `₹97.48` CM/ord, `66.51%` SLA, `1.81%` refund rate vs Post-launch (`W09–W16`): `144,383` orders, `₹575.30` AOV, `₹97.17` CM/ord, `66.58%` SLA, `1.81%` refund rate.
- **Test evidence:** `test_financial_formulas_and_ledger` + `9/9` structural reconciliations — **all PASS**.

### 3. Twelve Business Questions (20 marks)
- **Artifacts:** `src/metrics.py`, `sql/03_business_questions.sql`, `reports/business_answers.md`, `data/processed/key_metrics.json`, `reports/validation_report.md`.
- **Verified alignment:** All 12 answers independently verified against `sqlite3` SQL mirror (**`20/20` SQL checks PASS**) and regression-locked in `tests/test_metrics.py` + `tests/test_evaluation_audit.py::test_12_answers_and_bonus_tables_regression` (**PASS**). No verified answer changed.

### 4. Experiment Analysis (20 marks)
- **Artifacts:** `src/experiment_analysis.py`, `sql/05_experiment_analysis.sql`, `reports/experiment_readout.md`, `dashboard/pages/p5_experiment_analytics.py`.
- **Verified integrity & zero contamination (`test_experiment_zero_contamination` PASS):**
  - Control night orders with `delivery_fee != ₹25`: **`0`**.
  - Free-delivery night orders with `delivery_fee != ₹0`: **`0`**.
  - Users switching experiment groups: **`0`**.
  - Pre-launch orders with `₹0` delivery fee: **`0`**.
  - Post-launch daytime orders: **100% `₹15`** (`144,383` orders).
  - Inactive users properly retained in ITT denominator (`42,000` total; `1,666` with 0 delivered orders, `1,598` with 0 orders including cancelled).
- **City-level experiment results:** Free-delivery lift was positive in every city (`Gurugram +21.88%`, `Mumbai +18.12%`, `Bengaluru +10.74%`, `Hyderabad +10.47%`), **and incremental variable CM/user was negative in every city** (`−₹10.43` to `−₹14.23/user`).
- **Novelty & significance:** Pooled `+14.85%` (`p = 1.66e-10`) decayed from `+36.57%` (W09) to **`−0.03%`** (W16). Unique conversion (`+0.35 pp`, `p = 0.377`) and daytime spillover (`+0.95%`, `p = 0.275`) are not statistically significant.

### 5. Dashboard (12 marks)
- **Artifacts:** `app.py`, `dashboard/app.py`, `dashboard/components/data_service.py`, `dashboard/pages/p1_*.py` … `p7_*.py`.
- **Live `AppTest` verification (all 7 pages, zero exceptions):**
  - Pages 1–7 all rendered cleanly.
  - Page 4 dynamically filtered to `Mumbai` only.
  - Page 7 **Night vs Day Refund Rate** (exact formula `SUM(refund_gmv)/SUM(gmv)*100`, **not** count-based `4.62% / 2.99%`):
    - **Sidebar filter CHECKED (`Mumbai + Hyderabad`, `2026-10-01`–`2026-10-15`):** `**Night** vs **Day** (Refund Rate (%)): **2.53%** vs **1.78%** (diff: **0.75 pp**, **+42.13%**)` (`22,671` rows).
    - **Sidebar filter UNCHECKED (auto-recomputed, no Ask click):** `**Night** vs **Day** (Refund Rate (%)): **2.72%** vs **1.81%** (diff: **0.91 pp**, **+50.28%**)` (`173,726` rows).

### 6. CFO Memo (10 marks)
- **Artifact:** `reports/CFO_memo.md`, `reports/Zippto_Night_Owl_Final_Report.pdf`.
- **Strengths:** Clear **`MODIFY OPERATIONS`** decision backed by exact reconciled cash-impact bridge (`−₹6.32 L actual + ₹2.63 L end free delivery + ₹5.15 L consolidate 4 hubs = +₹1.47 L / 8 weeks`), explicit risks (SLA radius under consolidation, post-subsidy elasticity), and 8-week gate review plan.

### 7. AI Judgment (8 marks)
- **Artifacts:** `src/nlq/*`, `reports/ai_judgment.md`, `reports/ai_architecture.md`, `tests/test_ask_the_data.py`.
- **Safeguards:** Schema allowlisting, read-only SQL validation, deterministic fallback labeled transparently, optional LLM strict JSON validation & numeric-hallucination guard, ambiguity clarification, missing-data disclosures, and documented real catches (e.g., `-R` refund join bug, hidden duplicates, fixed-cost reallocation trap).

### 8. Bonus Analytics (up to 30 marks)
1. **Break-Even Sensitivity Matrix (`data/processed/bonus_breakeven_sensitivity.csv`):** At `₹2,300/store-night`, `₹58` rider, `₹7` pkg:
   - At `₹0` delivery fee & `₹475` AOV → needs **`61.9`** orders/store-night.
   - At `₹25` delivery fee & `₹475` AOV → needs **`37.0`** orders/store-night (Bengaluru `45.0`, Mumbai `40.1` clear or nearly clear!).
   - At `₹25` delivery fee & `₹525` AOV → drops to **`31.6`** orders/store-night.
2. **Rider & Store Operational Efficiency (`data/processed/bonus_rider_store_efficiency.csv`):** Bengaluru (`3.00` orders/rider/night, `44.96` orders/store/night) is nearly **2× more productive** than Hyderabad (`1.51` orders/rider/night, `22.59` orders/store/night) with identical `~12.5 min` avg delivery time and `~80%` SLA.
3. **City-Level Experiment Segmentation (`data/processed/bonus_city_experiment.csv`):** Shows subsidy destroys variable CM across all 4 cities.
4. **Pre-Launch vs Post-Launch Daytime Benchmark (`data/processed/bonus_pre_vs_post_day.csv`):** Rules out daytime cannibalization/halo.
5. **Parquet Acceleration:** `cleaned_orders` shrunk `116.8 MB → 19.6 MB` (`83.2%` smaller, `3.6×` faster read).
6. **4-Week Demand Forecasting** (`src/forecasting.py`) with chronological 6w/2w holdout & prediction intervals.

---

## 3. Executed Validation Summary

| Check | Command | Actual Result |
|---|---|---|
| Full `pytest` suite | `python -m pytest -v` | **`16 passed in 105.78s` (0 failed)** |
| SQL & structural reconciliation | `python -m src.validation` | **`9/9` reconciliations PASS, `20/20` SQL checks PASS** |
| All 7 Streamlit pages + filter + refund rate | `AppTest` sweep on `dashboard/app.py` | **7/7 pages OK, filtered P4 OK, P7 checked/unchecked refund rate verified** |
| Bonus table generation | `python -m src.bonus_analysis` | **4/4 reproducible CSVs generated** |

---

## 4. Remaining Limitations & Prioritized Next Work
1. **Live deployment not yet completed externally (Priority 1):** Directory is not yet a Git repository and has not been pushed to GitHub or deployed to Streamlit Community Cloud.
2. **PostgreSQL native execution (Priority 2):** `psql` is not installed locally; SQL was verified via equivalent ANSI SQL in `sqlite3`.
3. **Streamlit `use_container_width` deprecation warnings (Priority 3):** Non-blocking warnings appear in logs; can migrate to `width='stretch'` / `width='content'` in a future polish pass.
4. **Optional live LLM call test (Priority 4):** No `OPENAI_API_KEY` / `GEMINI_API_KEY` is configured locally; deterministic mode is active and verified, and `validate_llm_plan_dict()` is unit-tested.
5. **Short post-launch window (Inherent data limitation):** 8 weeks of night data limits annual seasonality modeling and post-Week-16 retention claims.
6. **Store consolidation spatial risk (Operational follow-up):** No delivery-distance/GPS coordinates exist in the dataset, so Gurugram/Hyderabad `4 → 2` hub consolidation must be validated against real delivery-radius heatmaps before execution.
