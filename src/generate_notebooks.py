"""Generate 6 clean, reproducible Jupyter notebooks in notebooks/ using nbformat."""
from __future__ import annotations

from pathlib import Path
import nbformat as nbf

NB_DIR = Path("notebooks")
NB_DIR.mkdir(parents=True, exist_ok=True)


def _make_nb(cells: list[tuple[str, str]]) -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    nb.metadata = {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.14"},
    }
    nb.cells = [
        nbf.v4.new_markdown_cell(content) if kind == "md" else nbf.v4.new_code_cell(content)
        for kind, content in cells
    ]
    return nb


def build_all_notebooks() -> None:
    specs = {
        "01_data_profiling.ipynb": [
            ("md", "# 01 — Data Profiling (Zippto Night Owl)\n\nInspects all 7 raw data files (`orders.csv`, `customers.csv`, `stores.csv`, `riders.csv`, `experiment_assignment.csv`, `cost_rider_by_hour.csv`, `cost_sheet.json`) for schemas, nulls, duplicates, timestamps, city spellings, refunds, test flags, and referential integrity."),
            ("code", "import sys, json\nfrom pathlib import Path\nimport pandas as pd\nsys.path.insert(0, str(Path('..').resolve()))\n\nRAW = Path('../data/raw')\norders = pd.read_csv(RAW / 'orders.csv')\ncustomers = pd.read_csv(RAW / 'customers.csv')\nstores = pd.read_csv(RAW / 'stores.csv')\nriders = pd.read_csv(RAW / 'riders.csv')\nexp = pd.read_csv(RAW / 'experiment_assignment.csv')\nhourly = pd.read_csv(RAW / 'cost_rider_by_hour.csv')\nprint('orders:', orders.shape, '| customers:', customers.shape, '| stores:', stores.shape, '| riders:', riders.shape, '| exp:', exp.shape)"),
            ("code", "print('--- Raw order statuses ---')\nprint(orders['status'].value_counts(dropna=False))\nprint('\\n--- Raw city variants (13 distinct) ---')\nprint(orders['city'].value_counts(dropna=False))\nprint('\\n--- Source system vs trailing Z (UTC check) ---')\nprint(pd.crosstab(orders['source_system'], orders['created_at'].str.endswith('Z'), margins=True))"),
            ("code", "print('Exact duplicate rows:', orders.duplicated().sum())\nprint('Total duplicate order_ids:', orders.duplicated(subset=['order_id']).sum())\nprint('is_test breakdown:', orders['is_test'].value_counts().to_dict())\nprint('Orders with customer_id missing from customers:', (~orders['customer_id'].isin(customers['customer_id'])).sum())\nprint('Sample refund rows:')\nprint(orders[orders['status']=='REFUNDED'][['order_id','gmv','created_at','city']].head(5))"),
        ],
        "02_data_cleaning.ipynb": [
            ("md", "# 02 — Data Cleaning & Audit Pipeline\n\nRuns `src.data_cleaning.clean_orders_pipeline()` to normalize cities (13→4), selectively convert UTC (`legacy_pos` / `Z`) → IST, remove all 3,702 duplicate rows (1,133 exact + 2,569 normalized), remove QA test orders, separate & link `-R` refunds to original orders, build the complete 896-row store-night ledger, and reconcile row counts to zero discrepancy."),
            ("code", "import sys\nfrom pathlib import Path\nimport pandas as pd\nsys.path.insert(0, str(Path('..').resolve()))\nfrom src.data_cleaning import clean_orders_pipeline\n\nres = clean_orders_pipeline(Path('../data/raw'), Path('../data/processed'), Path('../reports'))\nres['audit']"),
            ("code", "res['dq_summary']"),
            ("code", "# Verify zero anomalies remain\nc = res['cleaned_orders']\nprint('Unique order_ids == rows:', c['order_id'].nunique() == len(c))\nprint('Canonical cities:', sorted(c['city'].unique().tolist()))\nprint('Pre-launch night orders:', int(((~c['since_launch']) & c['is_night']).sum()))\nprint('Night orders at non-night stores:', int((c['is_night'] & (~c['night_enabled'])).sum()))\nprint('Zero-order store-nights in ledger:', int(res['store_night_ledger']['zero_order_night'].sum()))"),
        ],
        "03_exploratory_analysis.ipynb": [
            ("md", "# 03 — Exploratory Data Analysis\n\nExplores order volume trends across Weeks 1–16, night vs day distributions, AOV, delivery SLA, refund rates, and city-level patterns."),
            ("code", "import sys\nfrom pathlib import Path\nimport pandas as pd\nimport matplotlib.pyplot as plt\nsys.path.insert(0, str(Path('..').resolve()))\nfrom src.data_loader import load_processed_data\n\ndata = load_processed_data(Path('../data/processed'))\ndf = data['cleaned_orders']\npost = df[df['since_launch']]\nprint(post.groupby('day_part').agg(orders=('order_id','count'), aov=('gmv','mean'), on_time_pct=('is_on_time', lambda s: s.mean()*100), refund_rate_pct=('refund_gmv', lambda s: s.sum()/post.loc[s.index,'gmv'].sum()*100)).round(2))"),
            ("code", "wk = df.groupby(['week_num','day_part'])['order_id'].count().unstack(fill_value=0)\nwk.plot(kind='bar', stacked=True, figsize=(11,4), color=['#D97706','#312E81'], title='Weekly Delivered Orders (W01–W16)')\nplt.ylabel('Orders'); plt.tight_layout(); plt.show()"),
            ("code", "hr = post.groupby('hour_ist').agg(orders=('order_id','count'), aov=('gmv','mean'), on_time=('is_on_time','mean'))\nhr['on_time_pct'] = hr['on_time']*100\nprint(hr.round(2))"),
        ],
        "04_unit_economics.ipynb": [
            ("md", "# 04 — Financial Analysis & Unit Economics\n\nFull P&L decomposition from Gross GMV to Contribution Margin (before and after allocated ₹2,300/store-night fixed costs) across night vs day, city, hour, store, week, and experiment arm."),
            ("code", "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path('..').resolve()))\nfrom src.data_loader import load_processed_data\nfrom src.unit_economics import compute_all_unit_economics_tables\n\ndata = load_processed_data(Path('../data/processed'))\nue = compute_all_unit_economics_tables(data['cleaned_orders'], data['store_night_ledger'])\nue['waterfall_night']"),
            ("code", "print('--- City Night Profitability ---')\nprint(ue['city_night'][['city','orders','aov','net_rev_per_order','cm_before_store_per_order','store_cost_per_order','cm_per_order','contribution_margin']].round(2).to_string(index=False))"),
            ("code", "print('--- Store Night Profitability (16 Night-Enabled Stores) ---')\nprint(ue['store_night'][['store_id','city','orders','cm_before_store_per_order','store_cost_per_order','cm_per_order','contribution_margin']].round(2).to_string(index=False))"),
        ],
        "05_experiment_analysis.ipynb": [
            ("md", "# 05 — Randomized Experiment, Novelty Effect & Daytime Spillover\n\nEvaluates the 42,000-user free-delivery A/B test using ITT denominators, SRM & baseline balance checks, two-proportion z-tests, Welch + bootstrap 95% CIs, BH-FDR multiplicity correction, weekly novelty decay, and causal vs observational daytime spillover."),
            ("code", "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path('..').resolve()))\nfrom src.data_loader import load_processed_data, load_raw_tables\nfrom src.experiment_analysis import run_full_experiment_analysis\n\ndata = load_processed_data(Path('../data/processed'))\nraw = load_raw_tables(Path('../data/raw'))\nexp = run_full_experiment_analysis(data['cleaned_orders'], raw['customers'], raw['experiment_assignment'])\nprint('SRM p-value:', round(exp['balance']['srm_p_value'], 4), '| City chi2 p-value:', round(exp['balance']['city_p_value'], 4))\nexp['balance']['balance_table']"),
            ("code", "exp['outcomes'][['metric','level','free_delivery','control','abs_diff','rel_lift_pct','ci_95_low','ci_95_high','p_value','p_value_fdr']]"),
            ("code", "print(f\"Early lift (W09-W12): {exp['early_lift_pct_w1_w4']:+.2f}% | Late lift (W13-W16): {exp['late_lift_pct_w5_w8']:+.2f}%\")\nexp['weekly_novelty'][['week_label','t_conv_pct','c_conv_pct','t_freq','c_freq','freq_lift_pct','t_cm_per_order','c_cm_per_order','day_freq_lift_pct']]"),
        ],
        "06_demand_forecasting.ipynb": [
            ("md", "# 06 — Four-Week Night Demand Forecasting\n\nCompares Seasonal Naive, 3-Week Moving Average, Simple Exponential Smoothing, and Damped Holt Linear Trend using a chronological 6-week train / 2-week validation holdout (W15–W16), plus a 56-day Holt-Winters daily seasonality cross-check."),
            ("code", "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path('..').resolve()))\nfrom src.data_loader import load_processed_data\nfrom src.forecasting import forecast_night_demand\n\ndata = load_processed_data(Path('../data/processed'))\nfc = forecast_night_demand(data['cleaned_orders'], horizon=4)\nprint('Best model:', fc['best_model'])\nfc['comparison']"),
            ("code", "fc['forecast']"),
            ("code", "for lim in fc['limitations']:\n    print('-', lim)"),
        ],
    }

    for fname, cells in specs.items():
        nb = _make_nb(cells)
        out = NB_DIR / fname
        nbf.write(nb, out)
        print(f"Wrote {out}")


if __name__ == "__main__":
    build_all_notebooks()
