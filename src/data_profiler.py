"""Comprehensive data profiling for Zippto Night Owl raw datasets."""
from __future__ import annotations

import json
from pathlib import Path
import pandas as pd
import numpy as np

RAW_DIR = Path("data/raw")
REPORT_DIR = Path("reports")
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def profile_all() -> dict:
    files = {
        "orders": RAW_DIR / "orders.csv",
        "customers": RAW_DIR / "customers.csv",
        "stores": RAW_DIR / "stores.csv",
        "riders": RAW_DIR / "riders.csv",
        "experiment_assignment": RAW_DIR / "experiment_assignment.csv",
        "cost_rider_by_hour": RAW_DIR / "cost_rider_by_hour.csv",
    }
    dfs = {k: pd.read_csv(v) for k, v in files.items()}
    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cost_sheet = json.load(f)

    summary = {}
    print("=== BASIC TABLE OVERVIEW ===")
    for name, df in dfs.items():
        print(f"\n--- {name} ---")
        print(f"Shape: {df.shape[0]:,} rows x {df.shape[1]} cols")
        print(f"Exact duplicate rows: {df.duplicated().sum():,}")
        info = []
        for c in df.columns:
            nulls = int(df[c].isna().sum())
            nunique = int(df[c].nunique(dropna=True))
            dtype = str(df[c].dtype)
            info.append((c, dtype, nulls, nunique))
            print(f"  {c:20s} | {dtype:10s} | nulls={nulls:7,d} | distinct={nunique:7,d}")
        summary[name] = {
            "rows": int(df.shape[0]),
            "cols": int(df.shape[1]),
            "exact_dups": int(df.duplicated().sum()),
            "columns": info,
        }

    orders = dfs["orders"]
    customers = dfs["customers"]
    stores = dfs["stores"]
    riders = dfs["riders"]
    exp = dfs["experiment_assignment"]

    print("\n=== ORDERS DEEP DIVE ===")
    print("status value_counts:\n", orders["status"].value_counts(dropna=False).to_string())
    print("\nsource_system value_counts:\n", orders["source_system"].value_counts(dropna=False).to_string())
    print("\nis_test value_counts:\n", orders["is_test"].value_counts(dropna=False).to_string())
    print("\ncity value_counts (raw):\n", orders["city"].value_counts(dropna=False).to_string())
    print("\npromo_code value_counts:\n", orders["promo_code"].value_counts(dropna=False).to_string())
    print("\npromised_minutes value_counts:\n", orders["promised_minutes"].value_counts(dropna=False).to_string())
    print("\ndelivery_fee value_counts:\n", orders["delivery_fee"].value_counts(dropna=False).head(20).to_string())

    print("\n=== TIMESTAMP PATTERNS IN ORDERS ===")
    ts = orders["created_at"].astype(str)
    has_z = ts.str.endswith("Z")
    has_t = ts.str.contains("T", regex=False)
    has_plus = ts.str.contains(r"\+", regex=True)
    has_minus_tz = ts.str.contains(r"-\d{2}:\d{2}$", regex=True)
    print(f"Ends with Z: {has_z.sum():,}")
    print(f"Contains T:  {has_t.sum():,}")
    print(f"Contains +:  {has_plus.sum():,}")
    print(f"Ends -HH:MM: {has_minus_tz.sum():,}")
    print("Cross-tab source_system vs ends_with_Z:")
    print(pd.crosstab(orders["source_system"].fillna("NULL"), has_z, margins=True).to_string())
    print("Sample created_at by source_system:")
    for src, grp in orders.groupby(orders["source_system"].fillna("NULL")):
        print(f"  {src}: {grp['created_at'].head(5).tolist()}")
    # Check if any created_at fails parsing
    parsed_utc = pd.to_datetime(orders["created_at"], format="mixed", utc=True, errors="coerce")
    print(f"Unparseable created_at rows: {parsed_utc.isna().sum():,}")
    ist_preview = parsed_utc.dt.tz_convert("Asia/Kolkata")
    print(f"Date range (if all naive treated as UTC preview): {ist_preview.min()} -> {ist_preview.max()}")
    # Proper preview: Z / legacy_pos as UTC, others as IST
    src_mask = orders["source_system"] == "legacy_pos"
    print(f"source_system == 'legacy_pos' count: {src_mask.sum():,}")
    print(f"ends with Z count: {has_z.sum():,}")
    print(f"Difference (legacy_pos XOR Z): {(src_mask ^ has_z).sum():,}")
    if (src_mask ^ has_z).sum() > 0:
        print(orders.loc[src_mask ^ has_z, ["order_id", "created_at", "source_system"]].head(10).to_string())

    # Check timestamps for non-Z rows
    non_z = orders.loc[~has_z, "created_at"].astype(str)
    print("Non-Z timestamp lengths:", non_z.str.len().value_counts().to_dict())
    print("Sample non-Z:", non_z.head(5).tolist())
    # Check status vs created_at format
    print("Cross-tab status vs ends_with_Z:")
    print(pd.crosstab(orders["status"].fillna("NULL"), has_z, margins=True).to_string())

    print("\n=== DUPLICATE ORDER IDS DEEP DIVE ===")
    exact_dup_count = int(orders.duplicated().sum())
    print(f"Exact full-row duplicates: {exact_dup_count:,}")
    # Inspect order_id multiplicity
    id_counts = orders["order_id"].value_counts()
    print("order_id frequency distribution:")
    print(id_counts.value_counts().sort_index().to_string())
    dup_ids_all = orders[orders["order_id"].duplicated(keep=False)].sort_values(["order_id", "status"])
    print("Cross-tab of duplicate order_id rows by status:")
    print(dup_ids_all["status"].value_counts(dropna=False).to_string())
    # Check exact dup breakdown by status & is_test
    exact_dups = orders[orders.duplicated(keep="first")]
    print("Exact duplicate rows (keep='first') by status:")
    print(exact_dups["status"].value_counts(dropna=False).to_string())
    print("Exact duplicate rows (keep='first') by is_test:")
    print(exact_dups["is_test"].value_counts(dropna=False).to_string())
    # Check non-exact duplicate order_ids (same order_id, different row contents)
    dedup_exact = orders.drop_duplicates()
    non_exact_dup_ids = dedup_exact[dedup_exact["order_id"].duplicated(keep=False)].sort_values(["order_id", "status"])
    print(f"\nAfter exact drop_duplicates(): {len(dedup_exact):,} rows")
    print(f"Rows sharing order_id after exact drop_duplicates(): {len(non_exact_dup_ids):,}")
    print("Their status combinations:")
    combos = non_exact_dup_ids.groupby("order_id")["status"].apply(lambda s: "+".join(sorted(s.astype(str)))).value_counts()
    print(combos.to_string())
    print("\nSample non-exact dup order_ids (same status, if any):")
    same_status = non_exact_dup_ids.groupby("order_id")["status"].nunique()
    same_status_ids = same_status[same_status == 1].index
    print(f"Count of order_ids with >1 distinct row and SAME status: {len(same_status_ids):,}")
    if len(same_status_ids) > 0:
        print(non_exact_dup_ids[non_exact_dup_ids["order_id"].isin(same_status_ids[:3])].to_string())
    # Sample DELIVERED+REFUNDED pair
    dr_ids = non_exact_dup_ids.groupby("order_id")["status"].apply(lambda s: set(s) == {"DELIVERED", "REFUNDED"})
    dr_ids = dr_ids[dr_ids].index
    if len(dr_ids) > 0:
        print(f"\nCount of DELIVERED+REFUNDED pairs: {len(dr_ids):,}")
        print(non_exact_dup_ids[non_exact_dup_ids["order_id"].isin(dr_ids[:3])].to_string())
    # Check duplicates by (order_id, status)
    print(f"\nDuplicates on (order_id, status) in RAW: {orders.duplicated(subset=['order_id', 'status']).sum():,}")
    print(f"Duplicates on (order_id, status) after exact drop_duplicates: {dedup_exact.duplicated(subset=['order_id', 'status']).sum():,}")
    # Check if any exact dup differs only in city whitespace/case?
    norm_check = dedup_exact.copy()
    norm_check["city_norm"] = norm_check["city"].astype(str).str.strip().str.title()
    norm_dup_cnt = norm_check.duplicated(subset=["order_id", "status"]).sum()
    print(f"Duplicates on (order_id, status) after exact drop_dups: {norm_dup_cnt:,}")
    # Check if there are multiple DELIVERED rows with same order_id differing by anything
    deliv_dedup = dedup_exact[dedup_exact["status"] == "DELIVERED"]
    print(f"DELIVERED rows after exact drop_dups: {len(deliv_dedup):,}, unique order_ids: {deliv_dedup['order_id'].nunique():,}")
    # Check REFUNDED rows
    ref_dedup = dedup_exact[dedup_exact["status"] == "REFUNDED"]
    print(f"REFUNDED rows after exact drop_dups: {len(ref_dedup):,}, unique order_ids: {ref_dedup['order_id'].nunique():,}")
    unmatched_ref = ref_dedup[~ref_dedup["order_id"].isin(deliv_dedup["order_id"])]
    print(f"REFUNDED rows not matching any DELIVERED order_id: {len(unmatched_ref):,}")
    if len(unmatched_ref) > 0:
        print("Their status against ALL order_ids:")
        other = dedup_exact[dedup_exact["order_id"].isin(unmatched_ref["order_id"])]
        print(other["status"].value_counts().to_string())
        print(other.head(6).to_string())

    print("\n=== TEST ORDERS DEEP DIVE ===")
    print("Cross-tab is_test vs status (raw):")
    print(pd.crosstab(orders["is_test"].fillna("NULL"), orders["status"].fillna("NULL"), margins=True).to_string())
    print("Cross-tab is_test vs status (after exact drop_dups):")
    print(pd.crosstab(dedup_exact["is_test"].fillna("NULL"), dedup_exact["status"].fillna("NULL"), margins=True).to_string())
    print("Sample test orders:")
    print(orders[orders["is_test"] == True].head(5).to_string())

    print("\n=== NUMERICAL DISTRIBUTIONS (RAW ORDERS BY STATUS) ===")
    for col in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
        print(f"\n--- {col} ---")
        print(orders.groupby("status", dropna=False)[col].describe(percentiles=[0.01, 0.05, 0.5, 0.95, 0.99]).to_string())
        print(f"Negative count in DELIVERED: {((orders['status']=='DELIVERED') & (orders[col] < 0)).sum():,}")
        print(f"Zero count in DELIVERED: {((orders['status']=='DELIVERED') & (orders[col] == 0)).sum():,}")
        print(f"Null count in DELIVERED: {((orders['status']=='DELIVERED') & (orders[col].isna())).sum():,}")

    # Check discount > gmv
    print(f"\nDELIVERED where discount > gmv: {((orders['status']=='DELIVERED') & (orders['discount'] > orders['gmv'])).sum():,}")
    print(f"DELIVERED where delivered_minutes < 0: {((orders['status']=='DELIVERED') & (orders['delivered_minutes'] < 0)).sum():,}")
    print(f"DELIVERED where delivered_minutes > 120: {((orders['status']=='DELIVERED') & (orders['delivered_minutes'] > 120)).sum():,}")
    print(f"REFUNDED gmv sign: neg={(orders.loc[orders['status']=='REFUNDED','gmv']<0).sum():,}, zero={(orders.loc[orders['status']=='REFUNDED','gmv']==0).sum():,}, pos={(orders.loc[orders['status']=='REFUNDED','gmv']>0).sum():,}")
    print(f"REFUNDED discount sign: neg={(orders.loc[orders['status']=='REFUNDED','discount']<0).sum():,}, zero={(orders.loc[orders['status']=='REFUNDED','discount']==0).sum():,}, pos={(orders.loc[orders['status']=='REFUNDED','discount']>0).sum():,}")
    print(f"REFUNDED delivery_fee sign: neg={(orders.loc[orders['status']=='REFUNDED','delivery_fee']<0).sum():,}, zero={(orders.loc[orders['status']=='REFUNDED','delivery_fee']==0).sum():,}, pos={(orders.loc[orders['status']=='REFUNDED','delivery_fee']>0).sum():,}")

    # Compare refund gmv with original delivered gmv
    if len(ref_dedup) > 0:
        m = ref_dedup[["order_id", "gmv", "discount", "delivery_fee", "created_at"]].merge(
            deliv_dedup[["order_id", "gmv", "discount", "delivery_fee", "created_at"]],
            on="order_id", suffixes=("_ref", "_deliv"), how="left"
        )
        m["diff_gmv"] = (m["gmv_deliv"] + m["gmv_ref"]).round(2)
        print("\nRefund vs Original GMV check (gmv_deliv + gmv_ref):")
        print(f"  Exact full refund (diff == 0): {(m['diff_gmv'] == 0).sum():,}")
        print(f"  Partial refund (diff > 0):     {(m['diff_gmv'] > 0).sum():,}")
        print(f"  Over refund (diff < 0):        {(m['diff_gmv'] < 0).sum():,}")
        print(f"  Same created_at timestamp:     {(m['created_at_ref'] == m['created_at_deliv']).sum():,}")
        print(m[["order_id", "gmv_deliv", "gmv_ref", "diff_gmv", "created_at_deliv", "created_at_ref"]].head(5).to_string())

    print("\n=== DIMENSION TABLES & REFERENTIAL INTEGRITY ===")
    print("customers city:", customers["city"].value_counts(dropna=False).to_dict())
    print("customers signup_date min/max:", customers["signup_date"].min(), customers["signup_date"].max())
    print("customers unique ids:", customers["customer_id"].nunique(), "vs rows:", len(customers))
    print("stores city x night_enabled:")
    print(pd.crosstab(stores["city"], stores["night_enabled"], margins=True).to_string())
    print("riders city:", riders["city"].value_counts(dropna=False).to_dict())
    print("experiment_assignment groups:", exp["experiment_group"].value_counts(dropna=False).to_dict())
    print("experiment_assignment assigned_at:", exp["assigned_at"].value_counts(dropna=False).to_dict())
    print("experiment_assignment unique customer_ids:", exp["customer_id"].nunique(), "vs rows:", len(exp))

    print("\nReferential Integrity (orders -> dims):")
    print(f"  orders.customer_id not in customers: {(~orders['customer_id'].isin(customers['customer_id'])).sum():,}")
    print(f"  orders.store_id not in stores:       {(~orders['store_id'].isin(stores['store_id'])).sum():,}")
    print(f"  orders.rider_id not in riders:       {(~orders['rider_id'].isin(riders['rider_id'])).sum():,}")
    print(f"  orders.customer_id not in exp:       {(~orders['customer_id'].isin(exp['customer_id'])).sum():,}")
    print(f"  customers not in exp:                {(~customers['customer_id'].isin(exp['customer_id'])).sum():,}")
    print(f"  exp not in customers:                {(~exp['customer_id'].isin(customers['customer_id'])).sum():,}")

    # Check city mismatches after normalization
    o_norm = orders[["order_id", "customer_id", "store_id", "city"]].copy()
    o_norm["city_norm"] = o_norm["city"].astype(str).str.strip().str.title()
    o_norm = o_norm.merge(customers[["customer_id", "city"]].rename(columns={"city": "cust_city"}), on="customer_id", how="left")
    o_norm = o_norm.merge(stores[["store_id", "city", "night_enabled"]].rename(columns={"city": "store_city"}), on="store_id", how="left")
    print(f"  orders city_norm != cust_city:  {(o_norm['city_norm'] != o_norm['cust_city']).sum():,}")
    print(f"  orders city_norm != store_city: {(o_norm['city_norm'] != o_norm['store_city']).sum():,}")

    # Check if night orders ever go to night_enabled == False stores
    print("\n=== COST SHEET ===")
    print(json.dumps(cost_sheet, indent=2))
    print("Hourly rider cost rows:", len(dfs["cost_rider_by_hour"]), "hours:", sorted(dfs["cost_rider_by_hour"]["hour"].tolist()))

    # Save JSON summary
    with open(REPORT_DIR / "profile_raw.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("\nSaved reports/profile_raw.json")
    return summary


if __name__ == "__main__":
    profile_all()
