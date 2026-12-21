# ZIPPTO NIGHT OWL — Are Late-Night Orders Making or Losing Money?

End-to-end production-grade Data Analytics, Unit Economics, Experimentation, SQL, Forecasting & Interactive BI solution analyzing Zippto's midnight-to-4 AM IST grocery delivery launch across **Bengaluru, Mumbai, Gurugram, and Hyderabad**.

---

## Executive Verdict: **MODIFY OPERATIONS**

- **Are night orders profitable today?** **No.** Across 29,343 post-launch night orders (16.89% of volume), fully loaded contribution margin is **−₹21.52/order** (**−₹6,31,513** total over 8 weeks; ~₹41 L annualized burn) vs **+₹97.17/order** during the day.
- **Why?** Night orders are **variable-margin positive (+₹48.71/order)** *before* the ₹2,300/store-night fixed cost (₹20,60,800 total = ₹70.23/order). Low store density in Hyderabad (22.6 orders/store-night) and Gurugram (23.4) drives the vast majority of losses.
- **Should Zippto keep free delivery?** **No.** Pooled volume lift (+14.85%, *p* = 1.66e-10) decayed from **+36.57% in Week 1 to −0.03% in Week 8** while burning **₹12.48 incremental variable CM per assigned user** (~₹2.63 L over 8 weeks; allocated CM diff −₹19.17/user) with no statistically significant gain in unique conversion (*p* = 0.377) or daytime orders (+0.95%, *p* = 0.275).
- **Recommended path:** End free delivery immediately (standardize ₹25 fee) and consolidate night coverage in Gurugram & Hyderabad from 4 → 2 hubs each. Combined with strong repeat demand (**85.72%**) and superior night SLA (**80.31%** vs **66.58%** day), Night Owl flips from **−₹6.32 L** to a projected **+₹1.47 L per 8 weeks** (pending SLA radius validation).

---

## Key Visuals

| Weekly Orders (W01–W16) | Night Contribution Margin Bridge |
|---|---|
| ![Weekly Orders](screenshots/01_weekly_orders.png) | ![Night Waterfall](screenshots/02_night_waterfall.png) |

| City Profitability: Actual vs No-Subsidy | Experiment Novelty Decay |
|---|---|
| ![City Profitability](screenshots/03_city_profitability.png) | ![Experiment Novelty](screenshots/05_experiment_novelty.png) |

---

## Summary of All 12 Business Questions

Full SQL queries & methodology: [`reports/business_answers.md`](reports/business_answers.md) | [`sql/03_business_questions.sql`](sql/03_business_questions.sql).

| Q | Question | Verified Answer |
|---|---|---|
| Q1 | Delivered orders (16 weeks, cleaned) | **316,981** |
| Q2 | Net GMV by city since launch (ranked) | Bengaluru ₹3.21 Cr · Mumbai ₹2.92 Cr · Gurugram ₹1.70 Cr · Hyderabad ₹1.68 Cr |
| Q3 | Night order share since launch | **16.89%** (29,343 / 173,726) |
| Q4 | AOV since launch (Night / Day) | **₹475.08** / **₹575.30** |
| Q5 | On-time % since launch (Night / Day) | **80.31%** / **66.58%** |
| Q6 | Contribution margin / order (Night / Day) | **−₹21.52** (pre-store +₹48.71) / **+₹97.17** |
| Q7 | Worst city (CM / night order) | **Hyderabad (−₹52.14)** |
| Q8 | Night repeat rate (≥2 night orders) | **85.72%** (7,687 / 8,968) |
| Q9 | Refund rate (Night / Day) | **2.72%** / **1.81%** |
| Q10 | Duplicate order rows removed | **3,702** (1,133 exact + 2,569 normalized across city / UTC-IST) |
| Q11 | Raw rows stamped in UTC | **102,224** |
| Q12 | Free delivery vs control (orders/user) | **0.7467 vs 0.6501 (+14.85% lift)** |

---

## Project Architecture

```text
zippto-night-owl-analytics/
├── data/
│   ├── README.md                  # Data dictionary
│   ├── raw/                       # Preserved original source files
│   └── processed/                 # Cleaned datasets, ledger, exports
├── src/
│   ├── config.py                  # Definitions, IST timezone, city map
│   ├── data_profiler.py           # Raw schema & anomaly profiler
│   ├── data_loader.py             # Raw/processed loaders
│   ├── data_cleaning.py           # Auditable ETL & store-night ledger
│   ├── feature_engineering.py     # Time, night/day, weeks, SLA
│   ├── unit_economics.py          # Full P&L & waterfall engine
│   ├── metrics.py                 # All 12 business questions
│   ├── experiment_analysis.py     # Balance, ITT, bootstrap CIs, FDR, novelty
│   ├── forecasting.py             # 4-model chronological forecast
│   ├── ask_the_data.py            # Safe NLQ engine + SQL snippets
│   ├── validation.py              # 9 reconciliations + SQL-vs-Python check
│   ├── generate_notebooks.py      # Notebook builder
│   ├── generate_charts_and_pdf.py # Matplotlib charts + PDF report
│   └── run_pipeline.py            # End-to-end runner
├── sql/                           # PostgreSQL 14+ scripts (01–06)
├── dashboard/                     # 7-page interactive Streamlit app
├── notebooks/                     # 6 reproducible Jupyter notebooks
├── reports/                       # Markdown reports + Final PDF Report
├── tests/                         # Automated unit tests
├── screenshots/                   # High-DPI analytical visuals
├── requirements.txt
└── run_tests.py                   # Standalone test runner (pytest-compatible)
```

---

## Business Definitions (Consistent Across Python, SQL & Dashboard)
- **Timezone:** `Asia/Kolkata` (IST).
- **Night window:** `00:00:00 <= order_time_ist < 04:00:00`. Everything else is **Day**.
- **Launch timestamp:** `2026-09-28 00:00:00 IST` (Week 9).
- **Analysis period:** 16 weeks (`2026-08-03` to `2026-11-22 IST`; 56 post-launch nights).
- **Unit economics:** Gross margin = 22% of `(GMV − discount)`; Net revenue = goods GP + delivery fee; Packaging = ₹7/order; Rider = ₹58 (00–03), ₹42 (04–05, 22–23), ₹34 (06–21); Night store fixed cost = ₹2,300/store-night across all 16 night-enabled stores (896 store-nights).

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Configure an LLM key for Ask the Data narrative polish
cp .env.example .env
# Without any API key, the platform runs completely locally via its
# schema-validated deterministic BI engine.

# 3. Run full ETL + analytics pipeline (plus Parquet export for fast loading)
python -m src.run_pipeline
python -m src.export_parquet

# 4. Run SQL-vs-Python validation & automated pytest suite
python -m src.validation
pytest -v

# 5. Generate charts, PDF report, and notebooks
python -m src.generate_notebooks
python -m src.generate_charts_and_pdf

# 6. Launch interactive Streamlit dashboard (no login required)
streamlit run app.py
# (or: streamlit run dashboard/app.py)
```

### Gen AI Architecture & Ask the Data Guide
See [`reports/ai_architecture.md`](reports/ai_architecture.md) for the full NLU → QueryPlan → Schema Validator → Safe Executor → Explainer → Auto Chart flow, safeguards, and Parquet benchmarks:
- **Open-ended queries:** orders, revenue, net GMV, profitability, store/hour rankings, city comparisons, what-if store cost simulations, weekly growth, repeat-customer trends, free-delivery experiment & novelty decay, 4-week demand forecast, and live business recommendations.
- **Follow-up context & "Explain the Numbers":** *"Which city has the highest night orders?"* → *"What about its profitability?"* → *"Compare it with Mumbai."* → *"How did you calculate this?"*
- **Optional LLM mode:** Reads `OPENAI_API_KEY` or `GEMINI_API_KEY` strictly from environment variables; JSON query plans are allowlist-validated and narrative polish rejects unexpected fabricated numbers.
- **Parquet acceleration:** `cleaned_orders` shrunk from **116.8 MB CSV → 19.6 MB Parquet (83.2% smaller, 3.6× faster read)** — safely under GitHub's 100 MB file limit.

### PostgreSQL Setup
1. Create a database (PostgreSQL 14+) and run `sql/01_schema.sql`.
2. Bulk-load the raw CSVs using `\copy` (commands commented at bottom of `01_schema.sql`).
3. Run `sql/02_data_cleaning.sql` to populate `refunds`, `store_night_costs`, and `orders_cleaned`.
4. Run `sql/03_business_questions.sql` through `sql/06_customer_analysis.sql`.

### Deployment (Streamlit Community Cloud & GitHub)
1. Push repository to a public GitHub repo (`.gitignore` excludes `.env`, `backups/`, and oversized >100 MB CSVs; compact Parquet files remain deployable).
2. Connect repo on [share.streamlit.io](https://share.streamlit.io), set main file to `app.py` (or `dashboard/app.py`), optionally add `OPENAI_API_KEY` / `GEMINI_API_KEY` in Secrets, and deploy (public, no login required).
3. Final PDF report is ready at [`reports/Zippto_Night_Owl_Final_Report.pdf`](reports/Zippto_Night_Owl_Final_Report.pdf).

---

## Limitations & Responsible AI
- Only 8 post-launch weeks exist; long-term retention beyond W16 and annual seasonality cannot be established.
- Store consolidation assumes SLA remains acceptable across merged zones; validate delivery-radius heatmaps before cutting hubs.
- See [`reports/ai_judgment.md`](reports/ai_judgment.md) for genuine issues caught and fixed during development.
- Privacy: customer IDs are anonymized (`C000000`–`C041999`); no PII or credentials are stored.
