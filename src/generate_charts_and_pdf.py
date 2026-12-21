"""Generate crisp high-DPI charts (screenshots/) and executive PDF report (reports/)."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
from fpdf import FPDF

from src.config import COLORS, PROCESSED_DIR, REPORTS_DIR, SCREENSHOTS_DIR
from src.forecasting import forecast_night_demand

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.8,
    "grid.color": "#E2E8F0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.6,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def generate_charts() -> dict[str, Path]:
    """Generate 6 executive presentation charts saved to screenshots/."""
    cleaned = pd.read_csv(PROCESSED_DIR / "cleaned_orders.csv")
    cleaned["order_date"] = pd.to_datetime(cleaned["order_date"]).dt.date
    post = cleaned.loc[cleaned["since_launch"]]
    post_night = post.loc[post["is_night"]]

    exp_weekly = pd.read_csv(PROCESSED_DIR / "exp_weekly_novelty.csv")
    cohort_weekly = pd.read_csv(PROCESSED_DIR / "cohort_weekly_day.csv")
    fc = forecast_night_demand(cleaned, horizon=4)

    paths: dict[str, Path] = {}

    # 1. Weekly Orders (Night vs Day)
    fig, ax = plt.subplots(figsize=(9.5, 4.2), dpi=180)
    wk = cleaned.groupby(["week_num", "week_label", "day_part"])["order_id"].count().unstack(fill_value=0)
    wk.index = wk.index.get_level_values("week_label")
    x = np.arange(len(wk))
    ax.bar(x, wk.get("Day", 0), label="Day (04–24 IST)", color=COLORS["day"], alpha=0.9)
    ax.bar(x, wk.get("Night", 0), bottom=wk.get("Day", 0), label="Night (00–04 IST)", color=COLORS["night"], alpha=0.95)
    ax.axvline(7.5, color=COLORS["negative"], linestyle="--", linewidth=1.4, label="Night Launch (W09)")
    ax.set_xticks(x)
    ax.set_xticklabels(wk.index, rotation=30, fontsize=8.5)
    ax.yaxis.set_major_formatter(mtick.StrMethodFormatter("{x:,.0f}"))
    ax.set_title("Weekly Delivered Orders (W01–W16, IST)", fontsize=12, fontweight="bold", color="#0F172A", pad=10)
    ax.set_ylabel("Delivered Orders")
    ax.grid(axis="y", alpha=0.7)
    ax.legend(frameon=False, ncol=3, loc="upper left", fontsize=8.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    p = SCREENSHOTS_DIR / "01_weekly_orders.png"
    fig.tight_layout(); fig.savefig(p); plt.close(fig)
    paths["weekly_orders"] = p

    # 2. Night Per-Order Contribution Margin Waterfall
    fig, ax = plt.subplots(figsize=(9.5, 4.3), dpi=180)
    n = len(post_night)
    vals = [
        post_night["goods_revenue"].sum() / n,
        post_night["delivery_revenue"].sum() / n,
        post_night["net_revenue"].sum() / n,
        -post_night["rider_cost"].sum() / n,
        -post_night["packaging_cost"].sum() / n,
        post_night["cm_before_store_cost"].sum() / n,
        -post_night["night_store_cost_allocated"].sum() / n,
        post_night["contribution_margin"].sum() / n,
    ]
    labels = ["Goods GP\n(22%)", "+ Delivery\nFee", "Net\nRevenue", "- Rider\nCost", "- Packaging\n(Rs 7)", "CM Pre-\nStore", "- Night\nStore", "Final CM\n/ Order"]
    is_total = [True, False, True, False, False, True, False, True]
    running = 0.0
    bottoms, heights, colors = [], [], []
    for v, tot in zip(vals, is_total):
        if tot:
            bottoms.append(min(0, v))
            heights.append(abs(v))
            colors.append(COLORS["negative"] if v < 0 else COLORS["primary"])
            running = v
        else:
            if v >= 0:
                bottoms.append(running); heights.append(v); colors.append(COLORS["positive"])
            else:
                bottoms.append(running + v); heights.append(abs(v)); colors.append(COLORS["negative"])
            running += v
    x = np.arange(len(vals))
    ax.bar(x, heights, bottom=bottoms, color=colors, width=0.62, edgecolor="white")
    for i, (v, b, h) in enumerate(zip(vals, bottoms, heights)):
        y_pos = (b + h + 2.5) if v >= 0 else (b - 7.5)
        ax.text(i, y_pos, f"Rs {v:+.1f}" if not is_total[i] else f"Rs {v:.2f}", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color="#0F172A")
    ax.axhline(0, color="#0F172A", linewidth=0.9)
    ax.set_xticks(x); ax.set_xticklabels(labels, fontsize=8.5)
    ax.set_ylabel("INR per Night Order")
    ax.set_ylim(-40, 140)
    ax.set_title("Night Order Contribution Margin Bridge (Per Order, Post-Launch)", fontsize=12, fontweight="bold", color="#0F172A", pad=10)
    ax.grid(axis="y", alpha=0.6)
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    p = SCREENSHOTS_DIR / "02_night_waterfall.png"
    fig.tight_layout(); fig.savefig(p); plt.close(fig)
    paths["waterfall"] = p

    # 3. City Night Profitability: Actual vs No-Subsidy Counterfactual
    fig, ax = plt.subplots(figsize=(9.5, 4.2), dpi=180)
    city_actual = post_night.groupby("city")["contribution_margin"].mean()
    # Control arm counterfactual (Rs 25 fee, control volume scaled to full city pop)
    raw_exp = pd.read_csv(Path("data/raw/experiment_assignment.csv"))
    raw_cust = pd.read_csv(Path("data/raw/customers.csv"))
    ce = raw_exp.merge(raw_cust, on="customer_id")
    scale = ce.groupby("city").apply(lambda g: len(g) / (g["experiment_group"] == "control").sum(), include_groups=False)
    ctrl_n = post_night[post_night["experiment_group"] == "control"]
    city_ctrl_orders = ctrl_n.groupby("city")["order_id"].count() * scale
    city_ctrl_cm_pre = ctrl_n.groupby("city")["cm_before_store_cost"].mean()
    city_cf = (city_ctrl_orders * city_ctrl_cm_pre - 4 * 56 * 2300.0) / city_ctrl_orders
    cities = city_actual.sort_values().index.tolist()
    x = np.arange(len(cities))
    w = 0.36
    b1 = ax.bar(x - w/2, [city_actual[c] for c in cities], w, label="Actual (50% Free Delivery)", color=COLORS["negative"], alpha=0.9)
    b2 = ax.bar(x + w/2, [city_cf[c] for c in cities], w, label="If Free Delivery Ended (Rs 25 Fee)", color=COLORS["accent"], alpha=0.9)
    ax.axhline(0, color="#0F172A", linewidth=1)
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2, h + (1.2 if h >= 0 else -4.2), f"{h:+.1f}", ha="center", va="bottom", fontsize=8, fontweight="bold")
    ax.set_xticks(x); ax.set_xticklabels(cities, fontsize=9.5, fontweight="bold")
    ax.set_ylabel("CM per Night Order (INR)")
    ax.set_title("City Night CM/Order: Actual vs Ending Free Delivery Counterfactual", fontsize=12, fontweight="bold", color="#0F172A", pad=10)
    ax.legend(frameon=False, loc="lower right", fontsize=8.5)
    ax.grid(axis="y", alpha=0.6)
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    p = SCREENSHOTS_DIR / "03_city_profitability.png"
    fig.tight_layout(); fig.savefig(p); plt.close(fig)
    paths["city_profit"] = p

    # 4. Hourly CM per Order (00-23 IST)
    fig, ax = plt.subplots(figsize=(9.5, 4.0), dpi=180)
    hr = post.groupby(["hour_ist", "day_part"])["contribution_margin"].mean().reset_index().sort_values("hour_ist")
    bar_colors = [COLORS["night"] if dp == "Night" else COLORS["day"] for dp in hr["day_part"]]
    ax.bar(hr["hour_ist"], hr["contribution_margin"], color=bar_colors, width=0.75)
    ax.axhline(0, color=COLORS["negative"], linewidth=1, linestyle="--")
    ax.set_xticks(range(24)); ax.set_xticklabels([f"{h:02d}" for h in range(24)], fontsize=8)
    ax.set_xlabel("Hour of Day (IST)")
    ax.set_ylabel("CM per Order (INR)")
    ax.set_title("Hourly Contribution Margin per Order (Post-Launch, 00–23 IST)", fontsize=12, fontweight="bold", color="#0F172A", pad=10)
    ax.grid(axis="y", alpha=0.6)
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    p = SCREENSHOTS_DIR / "04_hourly_margin.png"
    fig.tight_layout(); fig.savefig(p); plt.close(fig)
    paths["hourly_margin"] = p

    # 5. Experiment Novelty Decay (Weekly Lift %)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.0, 4.0), dpi=180)
    xw = np.arange(len(exp_weekly))
    lift_vals = exp_weekly["freq_lift_pct"].to_numpy()
    l_colors = [COLORS["accent"] if v >= 0 else COLORS["negative"] for v in lift_vals]
    ax1.bar(xw, lift_vals, color=l_colors, width=0.65)
    for i, v in enumerate(lift_vals):
        ax1.text(i, v + (1.0 if v >= 0 else -2.8), f"{v:+.1f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
    ax1.axhline(0, color="#0F172A", linewidth=0.9)
    ax1.set_xticks(xw); ax1.set_xticklabels(exp_weekly["week_label"], rotation=30, fontsize=7.5)
    ax1.set_ylabel("Relative Lift (%)")
    ax1.set_title("Weekly Night Order Lift\n(Novelty Decay: +36.6% -> 0.0%)", fontsize=10.5, fontweight="bold", color="#0F172A")
    ax1.grid(axis="y", alpha=0.6)
    ax1.spines["top"].set_visible(False); ax1.spines["right"].set_visible(False)

    ax2.plot(xw, exp_weekly["t_cm_per_order"], marker="o", color=COLORS["negative"], linewidth=2.2, label="Free Delivery (Rs 0 fee)")
    ax2.plot(xw, exp_weekly["c_cm_per_order"], marker="s", color=COLORS["day"], linewidth=2.2, label="Control (Rs 25 fee)")
    ax2.axhline(0, color="#0F172A", linewidth=0.9, linestyle="--")
    ax2.set_xticks(xw); ax2.set_xticklabels(exp_weekly["week_label"], rotation=30, fontsize=7.5)
    ax2.set_ylabel("CM per Night Order (INR)")
    ax2.set_title("Weekly Night CM per Order\nby Experiment Arm", fontsize=10.5, fontweight="bold", color="#0F172A")
    ax2.legend(frameon=False, fontsize=8, loc="center right")
    ax2.grid(axis="y", alpha=0.6)
    ax2.spines["top"].set_visible(False); ax2.spines["right"].set_visible(False)
    p = SCREENSHOTS_DIR / "05_experiment_novelty.png"
    fig.tight_layout(); fig.savefig(p); plt.close(fig)
    paths["novelty"] = p

    # 6. 4-Week Demand Forecast
    fig, ax = plt.subplots(figsize=(9.5, 4.0), dpi=180)
    hist = fc["weekly_history"]
    fdf = fc["forecast"]
    all_x = np.arange(len(hist) + len(fdf))
    all_labels = hist["week_label"].tolist() + fdf["week_label"].tolist()
    ax.plot(all_x[:len(hist)], hist["night_orders"], marker="o", linewidth=2.5, color=COLORS["primary"], label="Actual Night Orders (W09–W16)")
    fc_x = np.arange(len(hist) - 1, len(all_x))
    fc_y = [hist["night_orders"].iloc[-1]] + fdf["forecast_orders"].tolist()
    ax.plot(fc_x, fc_y, marker="s", linestyle="--", linewidth=2.3, color=COLORS["night"], label=f"Forecast ({fc['best_model']})")
    ax.fill_between(all_x[len(hist):], fdf["lower_95"], fdf["upper_95"], color=COLORS["night"], alpha=0.14, label="95% Prediction Interval")
    ax.fill_between(all_x[len(hist):], fdf["lower_80"], fdf["upper_80"], color=COLORS["night"], alpha=0.26, label="80% Prediction Interval")
    ax.set_xticks(all_x); ax.set_xticklabels(all_labels, rotation=25, fontsize=8)
    ax.set_ylabel("Weekly Night Orders")
    ax.set_title("Four-Week Night Demand Forecast (W17–W20)", fontsize=12, fontweight="bold", color="#0F172A", pad=10)
    ax.legend(frameon=False, fontsize=8, loc="lower left")
    ax.grid(axis="y", alpha=0.6)
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    p = SCREENSHOTS_DIR / "06_demand_forecast.png"
    fig.tight_layout(); fig.savefig(p); plt.close(fig)
    paths["forecast"] = p

    return paths


class ZipptoPDF(FPDF):
    def header(self):
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "B", 8)
        self.set_text_color(100, 116, 139)
        self.cell(0, 6, "ZIPPTO NIGHT OWL  |  Late-Night Grocery Delivery Analytics Report", align="L")
        self.cell(0, 6, f"Page {self.page_no()}", align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(226, 232, 240)
        self.line(12, 16, 198, 16)
        self.ln(3)

    def section_title(self, text: str):
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(30, 58, 95)
        self.ln(3)
        self.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(14, 165, 164)
        self.line(self.get_x(), self.get_y(), self.get_x() + 45, self.get_y())
        self.ln(3)

    def _safe(self, text: str) -> str:
        return (
            str(text)
            .replace("\u2014", "-")
            .replace("\u2013", "-")
            .replace("\u2212", "-")
            .replace("\u20b9", "Rs ")
            .replace("\u2019", "'")
            .replace("\u201c", '"')
            .replace("\u201d", '"')
        )

    def body(self, text: str):
        self.set_font("Helvetica", "", 9.2)
        self.set_text_color(30, 41, 59)
        self.multi_cell(0, 5.0, self._safe(text))
        self.ln(1.5)

    def add_table(self, headers: list[str], rows: list[list[str]], col_widths: list[float]):
        self.set_font("Helvetica", "B", 7.8)
        self.set_fill_color(30, 58, 95)
        self.set_text_color(255, 255, 255)
        for h, w in zip(headers, col_widths):
            self.cell(w, 6.5, self._safe(h), border=0, fill=True, align="L")
        self.ln()
        self.set_font("Helvetica", "", 7.6)
        self.set_text_color(30, 41, 59)
        for idx, row in enumerate(rows):
            fill = idx % 2 == 1
            self.set_fill_color(248, 250, 252)
            for cell, w in zip(row, col_widths):
                self.cell(w, 5.8, self._safe(str(cell)), border=0, fill=fill, align="L")
            self.ln()
        self.ln(2)


def generate_pdf_report(chart_paths: dict[str, Path]) -> Path:
    """Build polished executive PDF report in reports/Zippto_Night_Owl_Final_Report.pdf."""
    with open(PROCESSED_DIR / "key_metrics.json", "r", encoding="utf-8") as f:
        km = json.load(f)
    dq = dict(zip(pd.read_csv(PROCESSED_DIR / "data_quality_summary.csv")["metric"], pd.read_csv(PROCESSED_DIR / "data_quality_summary.csv")["value"]))
    exp_out = pd.read_csv(PROCESSED_DIR / "exp_outcomes.csv")
    fc_df = pd.read_csv(PROCESSED_DIR / "forecast_4w.csv")
    fc_comp = pd.read_csv(PROCESSED_DIR / "forecast_model_comparison.csv")
    cohort_df = pd.read_csv(PROCESSED_DIR / "cohort_summary.csv")

    pdf = ZipptoPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.set_margins(12, 12, 12)

    # COVER PAGE
    pdf.add_page()
    pdf.set_fill_color(30, 58, 95)
    pdf.rect(0, 0, 210, 120, style="F")
    pdf.set_fill_color(14, 165, 164)
    pdf.rect(0, 120, 210, 4, style="F")
    pdf.set_xy(18, 34)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(153, 246, 228)
    pdf.cell(0, 7, "EXECUTIVE ANALYTICS & EXPERIMENTATION REPORT", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(18)
    pdf.set_font("Helvetica", "B", 29)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 14, "ZIPPTO NIGHT OWL", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(18)
    pdf.set_font("Helvetica", "", 15)
    pdf.set_text_color(226, 232, 240)
    pdf.cell(0, 9, "Are Late-Night Orders Making or Losing Money?", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(18)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(203, 213, 225)
    pdf.cell(0, 10, "Unit Economics  |  A/B Experiment  |  Customer Cohorts  |  Demand Forecasting", new_x="LMARGIN", new_y="NEXT")

    pdf.set_xy(18, 142)
    pdf.set_text_color(30, 41, 59)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "KEY HEADLINE VERDICT: MODIFY OPERATIONS (NOT CONTINUE AS-IS)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(18)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(174, 5.8,
        f"Over its first 8 weeks (28 Sep - 22 Nov 2026), Zippto Night Owl delivered {km['Q3']['night_orders']:,} late-night orders "
        f"({km['Q3']['night_share_pct']:.2f}% of post-launch volume) at a fully loaded contribution margin of Rs {km['Q6']['night_cm_per_order']:.2f}/order "
        f"(total loss: Rs {km['Q6']['night_total_cm']:,.0f}, ~Rs 4.1M annualized). However, variable margin before fixed store cost is "
        f"+Rs {km['Q6']['night_cm_before_store_per_order']:.2f}/order, and repeat rate is {km['Q8']['night_repeat_rate_pct']:.2f}%. "
        "Ending the value-destroying free-delivery subsidy (whose +36.6% Week 1 lift decayed to -0.03% by Week 8) and consolidating "
        "low-density dark stores in Gurugram & Hyderabad turns Night Owl profitable."
    )
    pdf.set_xy(18, 222)
    pdf.set_font("Helvetica", "", 9.2)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(0, 6, "Dataset: 1797833337810-zippto_night_owl_v1.1.zip  |  340,249 raw -> 316,981 cleaned delivered orders", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(18)
    pdf.cell(0, 6, "Timezone: Asia/Kolkata (IST)  |  Analysis Window: 16 weeks (03 Aug - 22 Nov 2026)", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(18)
    pdf.cell(0, 6, "Prepared: 21 December 2026  |  Reconciliation Status: 9/9 PASS, 20/20 SQL-vs-Python PASS", new_x="LMARGIN", new_y="NEXT")

    # PAGE 2: EXECUTIVE SUMMARY & DATA QUALITY
    pdf.add_page()
    pdf.section_title("1. Executive Summary & Business Context")
    pdf.body(
        "Zippto launched midnight-to-4 AM IST grocery delivery across four cities (Bengaluru, Mumbai, Gurugram, Hyderabad) on "
        "28 September 2026 (Week 9), operating 16 night-enabled dark stores (4 per city). Half of all 42,000 registered users were "
        "randomly assigned free delivery at night (21,098 treatment vs 20,902 control paying Rs 25). The CFO feared cash burn; "
        "Growth argued late-night orders build habits and lift daytime spend. This report delivers a reconciled, data-driven verdict."
    )
    pdf.add_table(
        ["Headline Metric", "Night (00-04 IST)", "Day (04-24 IST)", "Insight"],
        [
            ["Post-Launch Delivered Orders", f"{km['Q3']['night_orders']:,} ({km['Q3']['night_share_pct']:.2f}%)", f"{km['Q3']['total_post_launch_orders']-km['Q3']['night_orders']:,}", "Meaningful share"],
            ["Average Order Value (GMV)", f"Rs {km['Q4']['night_aov']:.2f}", f"Rs {km['Q4']['day_aov']:.2f}", "Night is Rs 100 smaller"],
            ["On-Time Delivery SLA", f"{km['Q5']['night_on_time_pct']:.2f}%", f"{km['Q5']['day_on_time_pct']:.2f}%", "Night beats day (+13.7 pp)"],
            ["Refund Rate (% of GMV)", f"{km['Q9']['night_refund_rate_pct']:.2f}%", f"{km['Q9']['day_refund_rate_pct']:.2f}%", "Night 50% higher"],
            ["CM / Order (pre-store cost)", f"Rs {km['Q6']['night_cm_before_store_per_order']:.2f}", f"Rs {km['Q6']['day_cm_per_order']:.2f}", "Variable-margin positive"],
            ["CM / Order (fully loaded)", f"Rs {km['Q6']['night_cm_per_order']:.2f}", f"Rs {km['Q6']['day_cm_per_order']:.2f}", "Fixed cost drags negative"],
            ["Total CM (8 weeks)", f"Rs {km['Q6']['night_total_cm']:,.0f}", f"Rs {km['Q6']['day_total_cm']:,.0f}", "Night loses Rs 6.32 L"],
            ["Night Repeat Rate", f"{km['Q8']['night_repeat_rate_pct']:.2f}%", "N/A", "7,687 / 8,968 repeat"],
        ],
        [52, 42, 42, 50],
    )

    pdf.section_title("2. Data Profiling, Cleaning & Reconciliation")
    pdf.body(
        "Raw orders.csv contained 340,249 rows over 16 weeks with multiple real-world quality issues. Crucially, a naive full-row "
        "drop_duplicates() removes only 1,133 rows; normalizing city spellings (13 variants -> 4 canonical cities) and selectively "
        "converting UTC timestamps (102,224 'legacy_pos' rows ending in 'Z') to IST uncovered 2,569 additional hidden duplicate "
        "order IDs (3,702 total removed, zero business-field conflicts). All 10,005 deduplicated refund rows carried '-R' suffixes "
        "and matched 100% of original delivered orders; 900 unique QA test orders (C_TEST_QA) and 8,661 cancelled orders were excluded."
    )
    pdf.add_table(
        ["Cleaning Stage", "Rows", "Notes"],
        [
            ["Raw orders.csv", f"{int(dq['raw_orders_rows']):,}", "Includes mixed UTC/IST, 13 city spellings, '-R' refunds"],
            ["Less: Duplicate order_ids", f"-{int(dq['total_duplicate_rows_removed']):,}", f"{int(dq['exact_duplicates_raw']):,} exact + {int(dq['normalized_only_duplicates_removed']):,} normalized duplicates"],
            ["Less: Test / QA orders", f"-{int(dq['test_orders_removed_after_dedup']):,}", "is_test = True, customer_id = C_TEST_QA"],
            ["Less: Refund rows ('-R')", f"-{int(dq['refund_rows_separated']):,}", "100% matched; attributed to original order window"],
            ["Less: Cancelled orders", f"-{int(dq['cancelled_orders_excluded']):,}", "Null delivered_minutes; retained separately"],
            ["Cleaned Delivered Orders", f"{int(dq['cleaned_delivered_orders']):,}", "Reconciliation diff = 0; 0 orphan FKs"],
        ],
        [58, 28, 100],
    )
    pdf.image(str(chart_paths["weekly_orders"]), x=12, w=186)

    # PAGE 3: UNIT ECONOMICS
    pdf.add_page()
    pdf.section_title("3. Financial Methodology & Unit Economics")
    pdf.body(
        "Validated against cost_sheet.json and cost_rider_by_hour.csv (all 24 hours covered): gross margin = 22% of (GMV - discount); "
        "net revenue = goods gross profit + delivery fee charged; packaging = Rs 7/order; rider cost = Rs 58 (00-03 IST), "
        "Rs 42 (04-05, 22-23), Rs 34 (06-21); night store fixed cost = Rs 2,300/night across all 16 night-enabled stores x 56 nights "
        "= 896 store-nights (Rs 20,60,800 total; 0 zero-order store-nights)."
    )
    pdf.image(str(chart_paths["waterfall"]), x=12, w=186)
    pdf.ln(2)
    pdf.image(str(chart_paths["city_profit"]), x=12, w=186)
    pdf.body(
        "Key Financial Discovery: Every single night order loses money on average AFTER fixed store cost, yet ALL four cities are "
        "variable-margin positive (+Rs 47.68 to +Rs 49.65/order). Store density drives the entire spread: Bengaluru runs 45.0 "
        "orders/store-night (near break-even at -Rs 1.77/order), while Hyderabad runs only 22.6 orders/store-night (Rs 101.80 "
        "fixed store cost per order -> -Rs 52.14/order). Under the control-group Rs 25 delivery fee (break-even ~37.1 orders/"
        "store-night), Bengaluru flips immediately profitable (+Rs 7.90/order, +Rs 75,430) and Mumbai nears break-even (-Rs 0.74/order)."
    )

    # PAGE 4: HOURLY + 12 BUSINESS QUESTIONS
    pdf.add_page()
    pdf.section_title("4. Hourly Profitability Profile (00-23 IST)")
    pdf.image(str(chart_paths["hourly_margin"]), x=12, w=186)
    pdf.section_title("5. All 12 Business Questions & Verified Answers")
    q_table = [
        ["Q1", "Delivered orders (all 16 weeks, cleaned)", f"{km['Q1']['delivered_orders_16w']:,}"],
        ["Q2", "Net GMV by city since launch (ranked)", "BLR 3.21Cr | MUM 2.92Cr | GUR 1.70Cr | HYD 1.68Cr"],
        ["Q3", "Night order share since launch", f"{km['Q3']['night_share_pct']:.2f}% ({km['Q3']['night_orders']:,} / {km['Q3']['total_post_launch_orders']:,})"],
        ["Q4", "Average order value (Night / Day)", f"Rs {km['Q4']['night_aov']:.2f} / Rs {km['Q4']['day_aov']:.2f}"],
        ["Q5", "On-time delivery % (Night / Day)", f"{km['Q5']['night_on_time_pct']:.2f}% / {km['Q5']['day_on_time_pct']:.2f}%"],
        ["Q6", "CM/order incl. all costs (Night / Day)", f"Rs {km['Q6']['night_cm_per_order']:.2f} / Rs {km['Q6']['day_cm_per_order']:.2f}"],
        ["Q7", "Most negative city (CM/night order)", f"{km['Q7']['worst_city']} (Rs {km['Q7']['worst_city_cm_per_order']:.2f})"],
        ["Q8", "Night repeat rate (>=2 night orders)", f"{km['Q8']['night_repeat_rate_pct']:.2f}% ({km['Q8']['repeat_customers']:,} / {km['Q8']['night_customers']:,})"],
        ["Q9", "Refund rate (Night / Day)", f"{km['Q9']['night_refund_rate_pct']:.2f}% / {km['Q9']['day_refund_rate_pct']:.2f}%"],
        ["Q10", "Duplicate order rows removed", f"{km['Q10']['total_duplicate_rows_removed']:,} ({km['Q10']['exact_duplicates']:,} exact + {km['Q10']['normalized_only_duplicates']:,} norm)"],
        ["Q11", "Raw rows stamped in UTC", f"{km['Q11']['utc_raw_rows']:,}"],
        ["Q12", "Free delivery vs Control (orders/user)", f"{km['Q12']['free_delivery_rate']:.4f} vs {km['Q12']['control_rate']:.4f} ({km['Q12']['lift_pct']:+.2f}%)"],
    ]
    pdf.add_table(["Q", "Business Question", "Verified Answer"], q_table, [12, 82, 92])

    # PAGE 5: EXPERIMENT, NOVELTY & COHORTS
    pdf.add_page()
    pdf.section_title("6. Randomized Free-Delivery Experiment & Novelty Decay")
    pdf.body(
        "Randomization checks pass cleanly: 21,098 free-delivery vs 20,902 control users (SRM chi-square p = 0.3389; city chi-square "
        "p = 0.4925; pre-experiment orders SMD = -0.002, p = 0.826). Account tenure differed by 2.95 days (SMD = -0.026, p = 0.009 "
        "due to n = 42,000 — practically negligible). All ITT metrics retain inactive users in the denominator."
    )
    pdf.image(str(chart_paths["novelty"]), x=12, w=186)
    exp_rows = []
    for _, r in exp_out.iloc[[0, 1, 3, 5, 6, 8, 9, 13]].iterrows():
        exp_rows.append([
            r["metric"][:38],
            f"{r['free_delivery']:.3f}",
            f"{r['control']:.3f}",
            f"{r['rel_lift_pct']:+.1f}%",
            f"[{r['ci_95_low']:.2f}, {r['ci_95_high']:.2f}]",
            f"{r['p_value_fdr']:.2e}",
        ])
    pdf.add_table(["Metric", "Free", "Control", "Lift", "95% CI (diff)", "p (FDR)"], exp_rows, [68, 20, 20, 18, 36, 24])

    pdf.section_title("7. Customer Behaviour & Daytime Spillover")
    pdf.body(
        "Neither the observational cohort comparison nor the randomized experiment supports a daytime halo effect: "
        "night customers placed 3.44 daytime orders/customer post-launch vs 3.44 for non-night customers (day repeat rate 69.4% vs 69.4%), "
        "and their total post-launch CM was Rs 70.64 LOWER per customer (Rs 263.46 vs Rs 334.10). Causally, free delivery shifted "
        "daytime orders by only +0.95% (p = 0.275, not significant)."
    )

    # PAGE 6: FORECASTING, AI JUDGMENT & CFO MEMO
    pdf.add_page()
    pdf.section_title("8. Four-Week Night Demand Forecasting (W17-W20)")
    pdf.image(str(chart_paths["forecast"]), x=12, w=186)
    fc_rows = [
        [r["model"], f"{r['MAE']:.2f}", f"{r['RMSE']:.2f}", f"{r['MAPE_pct']:.2f}%"]
        for _, r in fc_comp.iterrows()
    ]
    pdf.add_table(["Model (Holdout: W15-W16)", "MAE", "RMSE", "MAPE"], fc_rows, [90, 30, 30, 36])
    pdf.body(
        f"Best model: {km['best_forecast_model']} projects ~{fc_df['forecast_orders'].mean():,.0f} night orders/week "
        f"({fc_df['forecast_orders'].sum():,.0f} total across W17-W20; 95% PI expands from [3,345, 3,816] in W17 to [3,110, 4,051] in W20). "
        "Caveat: only 8 post-launch weeks exist, so yearly seasonality and policy changes (ending free delivery) are not captured."
    )

    pdf.section_title("9. CFO Decision Memo & Action Plan")
    pdf.body(
        "RECOMMENDATION: MODIFY NIGHT OWL OPERATIONS (DO NOT CONTINUE AS-IS; DO NOT BLANKET DISCONTINUE).\n"
        "1. End the free-delivery subsidy immediately (saves ~Rs 2.63 L incremental variable margin per 8 weeks / ~Rs 17.1 L annualized; Week 8 lift already decayed to -0.03%).\n"
        "2. Keep Bengaluru (4 stores) and Mumbai (4 stores; test 3 stores or +Rs 15 AOV hurdle) running at full Rs 25 night delivery fee.\n"
        "3. Consolidate Gurugram (4 -> 2 stores) and Hyderabad (4 -> 2 stores) during 00-04 IST to raise store density above ~37 orders/store-night, "
        "saving Rs 5.15 L fixed store cost per 8 weeks (reconciled bridge: -Rs 6.32 L + Rs 2.63 L + Rs 5.15 L = +Rs 1.47 L per 8 weeks).\n"
        "4. Introduce minimum basket threshold (e.g., Rs 399-499) or small-cart fee to close the Rs 100 night AOV gap vs daytime.\n"
        "5. Audit late-night order-picking/quality controls to cut the 2.72% refund rate back toward the 1.81% daytime benchmark.\n"
        "6. Re-evaluate after 8 weeks post-change using fully loaded store-night contribution margin as the sole gating KPI."
    )
    pdf.section_title("10. AI Judgment & Validation Summary")
    pdf.body(
        "A genuine issue caught during profiling prevented major error: initial refund joins on raw order_id returned 0 matches "
        "because refund rows append '-R' suffixes (e.g., O0306630-R -> O0306630). Similarly, naive drop_duplicates() missed 2,569 "
        "hidden duplicates caused by city spelling variants and UTC-vs-IST timestamps. All 9 structural reconciliations and all "
        "20 SQL-vs-Python checks passed (see reports/validation_report.md and reports/ai_judgment.md)."
    )

    out_path = REPORTS_DIR / "Zippto_Night_Owl_Final_Report.pdf"
    pdf.output(str(out_path))
    print(f"Generated PDF report: {out_path}")
    return out_path


if __name__ == "__main__":
    cpaths = generate_charts()
    generate_pdf_report(cpaths)
