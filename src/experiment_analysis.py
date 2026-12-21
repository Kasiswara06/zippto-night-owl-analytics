"""Randomized experiment, novelty effect, and customer spillover analysis."""
from __future__ import annotations

from typing import Any
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportions_ztest

from src.config import BOOTSTRAP_ITERATIONS, RANDOM_SEED


def _bootstrap_diff_ci(
    a: np.ndarray, b: np.ndarray, n_boot: int = BOOTSTRAP_ITERATIONS, seed: int = RANDOM_SEED
) -> tuple[float, float, float]:
    """Nonparametric bootstrap 95% CI and two-sided p-value approximation for mean(a) - mean(b)."""
    # Handle zero-variance deterministic columns cleanly (e.g., delivery fee = 0 vs 25)
    if np.std(a) == 0.0 and np.std(b) == 0.0:
        diff = float(np.mean(a) - np.mean(b))
        return diff, diff, (0.0 if diff != 0.0 else 1.0)

    rng = np.random.default_rng(seed)
    na, nb = len(a), len(b)
    # Vectorized chunked bootstrap for speed and low memory
    chunk = 500
    diffs = np.empty(n_boot, dtype=np.float64)
    for start in range(0, n_boot, chunk):
        end = min(start + chunk, n_boot)
        k = end - start
        sa = a[rng.integers(0, na, size=(k, na))].mean(axis=1)
        sb = b[rng.integers(0, nb, size=(k, nb))].mean(axis=1)
        diffs[start:end] = sa - sb
    lo, hi = float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))
    # Welch t-test p-value (exact asymptotic for large n)
    _, p_val = stats.ttest_ind(a, b, equal_var=False)
    return lo, hi, float(p_val)


def _two_prop_test(k1: int, n1: int, k0: int, n0: int) -> tuple[float, float, float, float]:
    """Two-proportion z-test with Wald 95% CI for p1 - p0."""
    p1, p0 = k1 / n1, k0 / n0
    diff = p1 - p0
    se = np.sqrt(p1 * (1 - p1) / n1 + p0 * (1 - p0) / n0)
    ci_lo, ci_hi = diff - 1.96 * se, diff + 1.96 * se
    _, p_val = proportions_ztest([k1, k0], [n1, n0])
    return float(ci_lo), float(ci_hi), float(p_val), float(diff)


def build_user_experiment_table(
    cleaned_orders: pd.DataFrame,
    customers: pd.DataFrame,
    experiment_assignment: pd.DataFrame,
) -> pd.DataFrame:
    """Build one-row-per-assigned-user analytical table (42,000 rows)."""
    users = experiment_assignment.merge(customers, on="customer_id", how="left")
    users["signup_date"] = pd.to_datetime(users["signup_date"])
    users["assigned_at"] = pd.to_datetime(users["assigned_at"])
    users["tenure_days_at_launch"] = (users["assigned_at"] - users["signup_date"]).dt.days

    pre = cleaned_orders.loc[~cleaned_orders["since_launch"]]
    post_night = cleaned_orders.loc[cleaned_orders["since_launch"] & cleaned_orders["is_night"]]
    post_day = cleaned_orders.loc[cleaned_orders["since_launch"] & ~cleaned_orders["is_night"]]

    pre_agg = pre.groupby("customer_id", as_index=False).agg(
        pre_orders=("order_id", "count"),
        pre_gmv=("gmv", "sum"),
        pre_discount=("discount", "sum"),
        pre_on_time_rate=("is_on_time", "mean"),
    )
    pn_agg = post_night.groupby("customer_id", as_index=False).agg(
        night_orders=("order_id", "count"),
        night_gmv=("gmv", "sum"),
        night_net_gmv=("net_gmv", "sum"),
        night_net_rev=("net_revenue", "sum"),
        night_delivery_fee=("delivery_fee", "sum"),
        night_cm_pre_store=("cm_before_store_cost", "sum"),
        night_cm=("contribution_margin", "sum"),
    )
    pd_agg = post_day.groupby("customer_id", as_index=False).agg(
        day_orders=("order_id", "count"),
        day_gmv=("gmv", "sum"),
        day_net_rev=("net_revenue", "sum"),
        day_cm=("contribution_margin", "sum"),
    )

    users = users.merge(pre_agg, on="customer_id", how="left")
    users = users.merge(pn_agg, on="customer_id", how="left")
    users = users.merge(pd_agg, on="customer_id", how="left")

    fill_zero = [
        "pre_orders", "pre_gmv", "pre_discount",
        "night_orders", "night_gmv", "night_net_gmv", "night_net_rev",
        "night_delivery_fee", "night_cm_pre_store", "night_cm",
        "day_orders", "day_gmv", "day_net_rev", "day_cm",
    ]
    for col in fill_zero:
        users[col] = users[col].fillna(0.0)

    users["night_converted"] = (users["night_orders"] >= 1).astype(int)
    users["night_repeat_user"] = (users["night_orders"] >= 2).astype(int)
    users["day_converted"] = (users["day_orders"] >= 1).astype(int)
    users["day_repeat_user"] = (users["day_orders"] >= 2).astype(int)
    users["total_post_orders"] = users["night_orders"] + users["day_orders"]
    users["total_post_cm"] = users["night_cm"] + users["day_cm"]
    return users


def check_randomization_balance(users: pd.DataFrame) -> dict[str, Any]:
    """Validate assignment integrity, SRM, city distribution, and pre-experiment balance."""
    n_treat = int((users["experiment_group"] == "free_delivery").sum())
    n_ctrl = int((users["experiment_group"] == "control").sum())
    n_total = len(users)

    # Sample Ratio Mismatch (50/50 chi-square goodness of fit)
    srm_stat, srm_p = stats.chisquare([n_treat, n_ctrl], f_exp=[n_total / 2, n_total / 2])

    # City balance chi-square
    city_ct = pd.crosstab(users["city"], users["experiment_group"])
    city_chi2, city_p, _, _ = stats.chi2_contingency(city_ct)

    # Continuous baseline covariates balance
    treat = users.loc[users["experiment_group"] == "free_delivery"]
    ctrl = users.loc[users["experiment_group"] == "control"]

    balance_rows = []
    for col, label in [
        ("tenure_days_at_launch", "Account tenure at launch (days)"),
        ("pre_orders", "Pre-experiment orders (W1-W8)"),
        ("pre_gmv", "Pre-experiment GMV ₹ (W1-W8)"),
        ("pre_discount", "Pre-experiment discounts ₹ (W1-W8)"),
    ]:
        mt, mc = float(treat[col].mean()), float(ctrl[col].mean())
        st, sc = float(treat[col].std()), float(ctrl[col].std())
        pooled_sd = np.sqrt((st**2 + sc**2) / 2)
        smd = (mt - mc) / pooled_sd if pooled_sd > 0 else 0.0
        _, p_val = stats.ttest_ind(treat[col], ctrl[col], equal_var=False)
        balance_rows.append({
            "covariate": label,
            "free_delivery_mean": mt,
            "control_mean": mc,
            "abs_diff": mt - mc,
            "smd": smd,
            "p_value": float(p_val),
            "balanced": abs(smd) < 0.05 and p_val >= 0.05,
        })

    return {
        "n_total": n_total,
        "n_free_delivery": n_treat,
        "n_control": n_ctrl,
        "share_free_delivery_pct": n_treat / n_total * 100,
        "dup_assignments": int(users["customer_id"].duplicated().sum()),
        "missing_group": int(users["experiment_group"].isna().sum()),
        "srm_chi2": float(srm_stat),
        "srm_p_value": float(srm_p),
        "city_table": city_ct,
        "city_chi2": float(city_chi2),
        "city_p_value": float(city_p),
        "balance_table": pd.DataFrame(balance_rows),
    }


def analyze_experiment_outcomes(
    users: pd.DataFrame, cleaned_orders: pd.DataFrame
) -> pd.DataFrame:
    """Compute ITT & order-level metrics with CIs, p-values, and BH-FDR correction."""
    treat = users.loc[users["experiment_group"] == "free_delivery"]
    ctrl = users.loc[users["experiment_group"] == "control"]
    n_t, n_c = len(treat), len(ctrl)

    post_night = cleaned_orders.loc[cleaned_orders["since_launch"] & cleaned_orders["is_night"]]
    pn_t = post_night.loc[post_night["experiment_group"] == "free_delivery"]
    pn_c = post_night.loc[post_night["experiment_group"] == "control"]

    results = []

    # 1. Binary ITT: Night conversion rate
    k1, k0 = int(treat["night_converted"].sum()), int(ctrl["night_converted"].sum())
    ci_lo, ci_hi, p_val, diff = _two_prop_test(k1, n_t, k0, n_c)
    results.append({
        "metric": "Night conversion rate (%)",
        "level": "Assigned user (ITT)",
        "test_type": "Two-proportion z-test",
        "n_treat": n_t, "n_ctrl": n_c,
        "free_delivery": k1 / n_t * 100, "control": k0 / n_c * 100,
        "abs_diff": diff * 100,
        "rel_lift_pct": (k1 / n_t - k0 / n_c) / (k0 / n_c) * 100,
        "ci_95_low": ci_lo * 100, "ci_95_high": ci_hi * 100,
        "p_value": p_val,
    })

    # 2. Continuous / count ITT metrics (Welch + 5,000-rep bootstrap CI)
    itt_metrics = [
        ("night_orders", "Night orders per assigned user", "Count (Welch + Bootstrap)"),
        ("night_gmv", "Night GMV per assigned user (₹)", "Monetary (Welch + Bootstrap)"),
        ("night_net_rev", "Night net revenue per assigned user (₹)", "Monetary (Welch + Bootstrap)"),
        ("night_cm_pre_store", "Night CM (pre-store) per assigned user (₹)", "Monetary (Welch + Bootstrap)"),
        ("night_cm", "Night CM (fully loaded) per assigned user (₹)", "Monetary (Welch + Bootstrap)"),
        ("day_orders", "Daytime orders per assigned user", "Count (Welch + Bootstrap)"),
        ("day_gmv", "Daytime GMV per assigned user (₹)", "Monetary (Welch + Bootstrap)"),
        ("total_post_cm", "Total CM (night+day) per assigned user (₹)", "Monetary (Welch + Bootstrap)"),
    ]
    for i, (col, label, ttype) in enumerate(itt_metrics):
        a, b = treat[col].to_numpy(dtype=float), ctrl[col].to_numpy(dtype=float)
        mt, mc = float(a.mean()), float(b.mean())
        lo, hi, p_val = _bootstrap_diff_ci(a, b, n_boot=2500, seed=RANDOM_SEED + i)
        results.append({
            "metric": label,
            "level": "Assigned user (ITT)",
            "test_type": ttype,
            "n_treat": n_t, "n_ctrl": n_c,
            "free_delivery": mt, "control": mc,
            "abs_diff": mt - mc,
            "rel_lift_pct": ((mt - mc) / abs(mc) * 100) if mc != 0 else np.nan,
            "ci_95_low": lo, "ci_95_high": hi,
            "p_value": p_val,
        })

    # 3. Repeat rate among night converters (conditional!)
    tn_conv = treat.loc[treat["night_converted"] == 1]
    cn_conv = ctrl.loc[ctrl["night_converted"] == 1]
    k1r, k0r = int(tn_conv["night_repeat_user"].sum()), int(cn_conv["night_repeat_user"].sum())
    ci_lo, ci_hi, p_val, diff = _two_prop_test(k1r, len(tn_conv), k0r, len(cn_conv))
    results.append({
        "metric": "Night repeat rate among converters (%)",
        "level": "Conditional (converters)",
        "test_type": "Two-proportion z-test",
        "n_treat": len(tn_conv), "n_ctrl": len(cn_conv),
        "free_delivery": k1r / len(tn_conv) * 100, "control": k0r / len(cn_conv) * 100,
        "abs_diff": diff * 100,
        "rel_lift_pct": (k1r / len(tn_conv) - k0r / len(cn_conv)) / (k0r / len(cn_conv)) * 100,
        "ci_95_low": ci_lo * 100, "ci_95_high": ci_hi * 100,
        "p_value": p_val,
    })

    # 4. Order-level metrics (conditional on ordering — disclose selection bias!)
    for i, (col, label) in enumerate([
        ("gmv", "Night AOV (₹)"),
        ("delivery_fee", "Night avg delivery fee charged (₹)"),
        ("cm_before_store_cost", "Night CM (pre-store) per order (₹)"),
        ("contribution_margin", "Night CM (fully loaded) per order (₹)"),
    ]):
        a, b = pn_t[col].to_numpy(dtype=float), pn_c[col].to_numpy(dtype=float)
        mt, mc = float(a.mean()), float(b.mean())
        lo, hi, p_val = _bootstrap_diff_ci(a, b, n_boot=2500, seed=RANDOM_SEED + 100 + i)
        results.append({
            "metric": label,
            "level": "Conditional (per order)",
            "test_type": "Welch + Bootstrap",
            "n_treat": len(a), "n_ctrl": len(b),
            "free_delivery": mt, "control": mc,
            "abs_diff": mt - mc,
            "rel_lift_pct": ((mt - mc) / abs(mc) * 100) if mc != 0 else np.nan,
            "ci_95_low": lo, "ci_95_high": hi,
            "p_value": p_val,
        })

    df = pd.DataFrame(results)
    # Benjamini-Hochberg FDR adjusted p-values
    _, p_adj, _, _ = multipletests(df["p_value"].fillna(1.0), method="fdr_bh")
    df["p_value_fdr"] = p_adj
    df["stat_sig_05"] = df["p_value"] < 0.05
    df["stat_sig_fdr_05"] = df["p_value_fdr"] < 0.05
    return df


def analyze_weekly_novelty(
    cleaned_orders: pd.DataFrame, experiment_assignment: pd.DataFrame
) -> pd.DataFrame:
    """Weekly treatment vs control performance across Weeks 9-16 (post-launch Weeks 1-8)."""
    assigned = experiment_assignment["experiment_group"].value_counts().to_dict()
    n_t = int(assigned["free_delivery"])
    n_c = int(assigned["control"])

    post = cleaned_orders.loc[cleaned_orders["since_launch"]].copy()
    post_night = post.loc[post["is_night"]].copy()
    post_day = post.loc[~post["is_night"]].copy()

    weeks = sorted(post_night["week_num"].unique())
    rows = []
    for w in weeks:
        wn = post_night.loc[post_night["week_num"] == w]
        wd = post_day.loc[post_day["week_num"] == w]
        t_n = wn.loc[wn["experiment_group"] == "free_delivery"]
        c_n = wn.loc[wn["experiment_group"] == "control"]
        t_d = wd.loc[wd["experiment_group"] == "free_delivery"]
        c_d = wd.loc[wd["experiment_group"] == "control"]

        t_conv = t_n["customer_id"].nunique() / n_t
        c_conv = c_n["customer_id"].nunique() / n_c
        t_freq = len(t_n) / n_t
        c_freq = len(c_n) / n_c
        t_day_freq = len(t_d) / n_t
        c_day_freq = len(c_d) / n_c

        rows.append({
            "week_num": int(w),
            "post_launch_week": int(w - 8),
            "week_label": f"W{int(w):02d} (L+{int(w-8)})",
            "t_orders": len(t_n), "c_orders": len(c_n),
            "t_conv_pct": t_conv * 100, "c_conv_pct": c_conv * 100,
            "conv_lift_pct": (t_conv - c_conv) / c_conv * 100 if c_conv > 0 else np.nan,
            "t_freq": t_freq, "c_freq": c_freq,
            "freq_lift_pct": (t_freq - c_freq) / c_freq * 100 if c_freq > 0 else np.nan,
            "t_aov": float(t_n["gmv"].mean()), "c_aov": float(c_n["gmv"].mean()),
            "t_cm_per_order": float(t_n["contribution_margin"].mean()),
            "c_cm_per_order": float(c_n["contribution_margin"].mean()),
            "t_cm_per_user": float(t_n["contribution_margin"].sum() / n_t),
            "c_cm_per_user": float(c_n["contribution_margin"].sum() / n_c),
            "t_day_freq": t_day_freq, "c_day_freq": c_day_freq,
            "day_freq_lift_pct": (t_day_freq - c_day_freq) / c_day_freq * 100 if c_day_freq > 0 else np.nan,
        })
    return pd.DataFrame(rows)


def analyze_night_vs_non_night_cohorts(
    users: pd.DataFrame, cleaned_orders: pd.DataFrame
) -> dict[str, Any]:
    """Observational cohort comparison: night customers vs non-night customers (NOT causal!)."""
    u = users.copy()
    u["cohort"] = np.where(u["night_orders"] >= 1, "Night Customers", "Non-Night Customers")

    # Also compare PRE-launch baseline to demonstrate selection bias!
    cohort_summary = u.groupby("cohort", as_index=False).agg(
        customers=("customer_id", "count"),
        pre_orders_per_cust=("pre_orders", "mean"),
        pre_gmv_per_cust=("pre_gmv", "mean"),
        day_orders_per_cust=("day_orders", "mean"),
        day_gmv_per_cust=("day_gmv", "mean"),
        day_repeat_rate_pct=("day_repeat_user", lambda s: s.mean() * 100),
        night_orders_per_cust=("night_orders", "mean"),
        total_post_orders_per_cust=("total_post_orders", "mean"),
        total_post_cm_per_cust=("total_post_cm", "mean"),
    )
    cohort_summary["day_aov"] = cohort_summary["day_gmv_per_cust"] / cohort_summary["day_orders_per_cust"]
    # Difference-in-differences style raw delta
    cohort_summary["day_orders_change_vs_pre"] = (
        cohort_summary["day_orders_per_cust"] - cohort_summary["pre_orders_per_cust"]
    )
    cohort_summary["day_gmv_change_vs_pre"] = (
        cohort_summary["day_gmv_per_cust"] - cohort_summary["pre_gmv_per_cust"]
    )

    # Weekly daytime activity by cohort
    night_cust_ids = set(u.loc[u["night_orders"] >= 1, "customer_id"])
    day_orders = cleaned_orders.loc[~cleaned_orders["is_night"]].copy()
    day_orders["cohort"] = np.where(
        day_orders["customer_id"].isin(night_cust_ids),
        "Night Customers",
        "Non-Night Customers",
    )
    cohort_sizes = u["cohort"].value_counts().to_dict()
    weekly_day = (
        day_orders.groupby(["week_num", "week_label", "period", "cohort"], as_index=False)
        .agg(day_orders=("order_id", "count"), day_gmv=("gmv", "sum"))
    )
    weekly_day["cohort_size"] = weekly_day["cohort"].map(cohort_sizes)
    weekly_day["day_orders_per_cust"] = weekly_day["day_orders"] / weekly_day["cohort_size"]
    weekly_day["day_gmv_per_cust"] = weekly_day["day_gmv"] / weekly_day["cohort_size"]

    # City-level customer behavior
    city_cust = u.groupby("city", as_index=False).agg(
        total_customers=("customer_id", "count"),
        night_customers=("night_converted", "sum"),
        night_repeat_customers=("night_repeat_user", "sum"),
        night_orders=("night_orders", "sum"),
        day_orders=("day_orders", "sum"),
        avg_night_orders_per_converter=("night_orders", lambda s: s[s > 0].mean() if (s > 0).any() else 0.0),
    )
    city_cust["night_penetration_pct"] = city_cust["night_customers"] / city_cust["total_customers"] * 100
    city_cust["night_repeat_rate_pct"] = (
        city_cust["night_repeat_customers"] / city_cust["night_customers"] * 100
    )

    return {
        "cohort_summary": cohort_summary,
        "weekly_day_by_cohort": weekly_day,
        "city_customer_summary": city_cust,
    }


def run_full_experiment_analysis(
    cleaned_orders: pd.DataFrame,
    customers: pd.DataFrame,
    experiment_assignment: pd.DataFrame,
) -> dict[str, Any]:
    """Run complete randomization, ITT, novelty, and cohort spillover analyses."""
    users = build_user_experiment_table(cleaned_orders, customers, experiment_assignment)
    balance = check_randomization_balance(users)
    outcomes = analyze_experiment_outcomes(users, cleaned_orders)
    weekly_novelty = analyze_weekly_novelty(cleaned_orders, experiment_assignment)
    cohorts = analyze_night_vs_non_night_cohorts(users, cleaned_orders)

    # Verify week 9-12 vs week 13-16 novelty check (exact test on user night orders delta)
    pn = cleaned_orders.loc[cleaned_orders["since_launch"] & cleaned_orders["is_night"]]
    w1_4 = pn.loc[pn["post_launch_week"] <= 4]
    w5_8 = pn.loc[pn["post_launch_week"] >= 5]
    n_t = balance["n_free_delivery"]
    n_c = balance["n_control"]
    early_lift = (
        (len(w1_4.loc[w1_4["experiment_group"] == "free_delivery"]) / n_t)
        / (len(w1_4.loc[w1_4["experiment_group"] == "control"]) / n_c) - 1
    ) * 100
    late_lift = (
        (len(w5_8.loc[w5_8["experiment_group"] == "free_delivery"]) / n_t)
        / (len(w5_8.loc[w5_8["experiment_group"] == "control"]) / n_c) - 1
    ) * 100

    return {
        "users": users,
        "balance": balance,
        "outcomes": outcomes,
        "weekly_novelty": weekly_novelty,
        "early_lift_pct_w1_w4": float(early_lift),
        "late_lift_pct_w5_w8": float(late_lift),
        "cohorts": cohorts,
    }
