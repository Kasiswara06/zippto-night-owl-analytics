# Zippto Night Owl — Answers to All 12 Business Questions

All answers are computed directly from the cleaned analytical dataset (`data/processed/cleaned_orders.csv`, produced from `data/raw/orders.csv`) using consistent IST definitions (`Night`: `00:00:00–03:59:59 IST`, `Since launch`: `>= 2026-09-28 00:00:00 IST`).
Executable PostgreSQL SQL queries are in [`sql/03_business_questions.sql`](../sql/03_business_questions.sql). Every query was cross-verified against Python in `reports/validation_report.md` (**20/20 SQL checks PASS**).

---

### Q1. How many delivered orders are there after cleaning across all 16 weeks?
- **Result:** **316,981** delivered orders.
- **Methodology:** Raw rows (340,249) − duplicate `order_id`s (3,702) − unique QA test orders (900) − unique refund rows (10,005) − unique cancelled orders (8,661) = **316,981**.
- **SQL:** `SELECT COUNT(*) AS delivered_orders_16_weeks FROM orders_cleaned;`
- **Business Interpretation:** Clean 16-week base (143,255 pre-launch in W01–W08; 173,726 post-launch in W09–W16).

---

### Q2. What is net GMV (GMV minus refunds) by city since launch, ranked?
| Rank | City | Delivered Orders | Gross GMV (₹) | Refunded GMV (₹) | Net GMV (₹) |
|---:|---|---:|---:|---:|---:|
| 1 | **Bengaluru** | 58,749 | 32,768,928.70 | 645,156.96 | **32,123,771.74** |
| 2 | **Mumbai** | 53,326 | 29,750,190.00 | 586,162.51 | **29,164,027.49** |
| 3 | **Gurugram** | 31,009 | 17,351,666.92 | 334,294.26 | **17,017,372.66** |
| 4 | **Hyderabad** | 30,642 | 17,133,019.82 | 317,167.30 | **16,815,852.52** |

- **Methodology:** Refunds (`-R` suffix) linked to original delivered `order_id` and attributed to the original order's city and timestamp. Total post-launch Net GMV = **₹95,121,024.41**.
- **Business Interpretation:** Bengaluru and Mumbai represent ~64% of total post-launch Net GMV — and also have nearly double the dark-store order density at night compared to Gurugram and Hyderabad.

---

### Q3. What is the percentage share of orders since launch that are night orders?
- **Result:** **16.89%** (**29,343** night orders / **173,726** total post-launch orders).
- **Methodology:** IST hour in `{0, 1, 2, 3}` on cleaned delivered orders placed on or after `2026-09-28 00:00:00 IST`.
- **Business Interpretation:** Roughly 1 in 6 post-launch orders occurs between midnight and 4 AM — a meaningful operational share that cannot be ignored financially.

---

### Q4. What is average order value (GMV) for night and day orders since launch?
- **Result:** Night AOV = **₹475.08** | Day AOV = **₹575.30** (difference: **−₹100.22**, or **−17.4%**).
- **Methodology:** `AVG(gmv)` across post-launch cleaned delivered orders by `day_part`.
- **Business Interpretation:** Smaller late-night baskets yield ~₹22 lower goods gross profit per order at a 22% margin — compounding the higher ₹58/order night rider cost.

---

### Q5. What is the on-time percentage for night and day orders since launch?
- **Result:** Night on-time % = **80.31%** | Day on-time % = **66.58%** (+13.73 pp advantage at night).
- **Methodology:** `delivered_minutes <= promised_minutes` on post-launch cleaned delivered orders.
- **Business Interpretation:** Operational speed is **not** the problem at night; lower traffic makes late-night fulfillment significantly more reliable than daytime.

---

### Q6. What is contribution margin per order for night and day since launch (incl. rider, packaging, night store cost)?
- **Result:**
  - **Night CM/order (fully loaded):** **₹-21.52** (total **₹-631,513.43** over 8 weeks).
  - **Night CM/order (before night store cost):** **+₹48.71** (variable-margin positive!).
  - **Day CM/order:** **+₹97.17** (total **₹14,030,313.76** over 8 weeks).
- **Methodology:** `Net revenue = 0.22*(GMV - discount) + delivery_fee`. Subtract `rider_cost` (₹58 night / ₹34–42 day), `packaging_cost` (₹7), and allocated `night_store_cost` (₹2,300/store-night across full 896-row store-night ledger = ₹2,060,800, or ₹70.23/night order).
- **Business Interpretation:** Fixed dark-store cost (₹70.23/order) turns a variable-margin-positive business (+₹48.71/order) into a **−₹21.52/order cash drain**.

---

### Q7. Which city has the most negative contribution margin per night order?
- **Result:** **Hyderabad** at **₹-52.14 / night order** (total: ₹-263,896.17 on 5,061 orders).

| City | Night Orders | Orders / Store-Night | CM Pre-Store / Ord (₹) | Store Cost / Ord (₹) | Fully Loaded CM / Ord (₹) | Total Night CM (₹) |
|---|---:|---:|---:|---:|---:|---:|
| **Hyderabad** | 5,061 | 22.6 | +49.65 | 101.80 | **-52.14** | -263,896 |
| **Gurugram** | 5,239 | 23.4 | +47.68 | 98.34 | **-50.65** | -265,380 |
| **Mumbai** | 8,973 | 40.1 | +48.01 | 57.42 | **-9.41** | -84,422 |
| **Bengaluru** | 10,070 | 45.0 | +49.39 | 51.16 | **-1.77** | -17,816 |

- **Business Interpretation:** Variable margins are virtually identical across all four cities (~₹48–50/order). **Pure store density** explains the entire loss gap. Note: on *total INR lost*, Gurugram (−₹265,380) edges out Hyderabad (−₹263,896) by ₹1,484.

---

### Q8. What is the night repeat rate?
- **Result:** **85.72%** (**7,687** repeat customers out of **8,968** customers with ≥1 night order since launch).
- **Methodology:** Count of distinct customers with ≥2 delivered night orders divided by count with ≥1 delivered night order since launch.
- **Business Interpretation:** Once customers adopt night delivery, they return frequently — strong evidence of genuine utility, supporting **redesign/optimization** rather than blanket shutdown.

---

### Q9. What is the refund rate for night and day orders since launch?
- **Result:** Night refund rate = **2.72%** | Day refund rate = **1.81%** (night is **50% higher**).
- **Methodology:** `SUM(refund_gmv) / SUM(gmv) * 100`, with refunds attributed to the original order's night/day window (not the refund timestamp logged ~6 hours later).
- **Business Interpretation:** Elevated late-night refunds warrant a picking-accuracy/quality audit (even though they are not the primary driver of the −₹21.52/order loss).

---

### Q10. How many duplicate order rows were removed?
- **Result:** **3,702** duplicate order rows removed (**1,133** exact full-row duplicates + **2,569** normalized duplicates differing only in `city` spelling and/or UTC vs IST `created_at`/`source_system`).
- **Methodology:** Normalized city & UTC→IST first, verified 0 conflicts across all business columns, then deduplicated by `order_id` preferring native IST `app` record.

---

### Q11. How many raw rows have timestamps stamped in UTC?
- **Result:** **102,224** raw rows (**30.04%** of raw `orders.csv`).
- **Methodology:** Exact 1-to-1 match between `source_system = 'legacy_pos'` and `created_at` ending in `'Z'` (0 XOR discrepancies).

---

### Q12. Experiment: Night orders per assigned user (free delivery vs control) & % lift?
- **Result:**
  - **Free delivery:** **0.7467** night orders/assigned user (`15,754 / 21,098`)
  - **Control:** **0.6501** night orders/assigned user (`13,589 / 20,902`)
  - **Absolute difference:** **+0.0966** night orders/user (95% bootstrap CI: `[+0.0681, +0.1264]`, *p* = `1.66e-10`)
  - **Relative lift:** **+14.85%**
- **Methodology:** Intent-to-treat (ITT) denominator includes **all 42,000 assigned users**, including inactive users.
- **Business Interpretation:** While pooled lift is +14.85%, **weekly lift decayed from +36.57% in W09 to −0.03% in W16** — a textbook novelty effect that destroyed **₹19.17 CM per assigned user**.
