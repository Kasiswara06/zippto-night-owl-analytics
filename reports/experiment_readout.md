# Zippto Night Owl — Randomized Experiment Readout

## 1. Experiment Design & Integrity Checks
- **Intervention:** Night free delivery (`delivery_fee = ₹0`) vs Control (`delivery_fee = ₹25`) for midnight–4 AM IST orders.
- **Unit of Randomization:** Customer (`customer_id`), assigned on **28 September 2026** (Week 9 launch).
- **Sample Size:** **42,000** assigned users (`free_delivery`: **21,098** [50.23%]; `control`: **20,902** [49.77%]).
- **Duplicate / Missing Assignments:** 0 duplicates, 0 missing groups.
- **Sample Ratio Mismatch (SRM):** χ² test *p* = **0.3389** (PASS — no SRM).
- **City Distribution Balance:** χ² test *p* = **0.4925** (PASS — balanced across all 4 cities).

### Baseline Covariate Balance (Pre-Launch W01–W08)

| Covariate | Free Delivery Mean | Control Mean | Abs Diff | SMD | *p*-value | Practical Balance |
|---|---:|---:|---:|---:|---:|---|
| Account tenure at launch (days) | 253.62 | 256.57 | −2.95 | −0.0256 | 0.0088 | Negligible SMD (<0.05) |
| Pre-experiment orders (W1–W8) | 3.4076 | 3.4141 | −0.0065 | −0.0021 | 0.8257 | Balanced |
| Pre-experiment GMV (₹, W1–W8) | 1,961.78 | 1,972.91 | −11.13 | −0.0061 | 0.5337 | Balanced |
| Pre-experiment discounts (₹, W1–W8) | 40.24 | 40.53 | −0.30 | −0.0050 | 0.6093 | Balanced |

> **Methodological Note:** Account tenure shows *p* = 0.0088 purely due to high statistical power at *n* = 42,000. Its Standardized Mean Difference (`SMD = −0.026`) is well below the conventional 0.05 balance threshold and is practically negligible.

---

## 2. Primary & Secondary Outcomes (BH-FDR Adjusted)

| Metric | Level | Free Delivery | Control | Abs Diff | Rel Lift | 95% CI (Diff) | *p* (raw) | *p* (BH-FDR) |
|---|---|---:|---:|---:|---:|---|---:|---:|
| Night conversion rate (%) | ITT | 21.53% | 21.18% | +0.35 pp | +1.67% | [−0.43, +1.14] | 3.77e-01 | 4.06e-01 |
| Night orders / assigned user | ITT | 0.7467 | 0.6501 | +0.0966 | +14.85% | [+0.068, +0.126] | 1.66e-10 | 3.32e-10 |
| Night GMV / assigned user (₹) | ITT | 355.09 | 308.51 | +46.57 | +15.10% | [+32.61, +60.58] | 3.47e-10 | 6.08e-10 |
| Night net rev / assigned user (₹) | ITT | 76.36 | 82.56 | −6.20 | −7.51% | [−9.56, −2.65] | 4.61e-04 | 6.46e-04 |
| Night CM pre-store / user (₹) | ITT | 27.82 | 40.30 | −12.48 | −30.96% | [−14.22, −10.79] | 5.50e-48 | 1.54e-47 |
| **Night CM loaded / user (₹)** | **ITT** | **−24.58** | **−5.41** | **−19.17** | **−354.6%** | **[−20.52, −17.81]** | **4.88e-174** | **1.71e-173** |
| Daytime orders / assigned user | ITT | 3.4539 | 3.4213 | +0.0326 | +0.95% | [−0.027, +0.091] | 2.75e-01 | 3.21e-01 |
| Daytime GMV / assigned user (₹) | ITT | 1,991.34 | 1,963.94 | +27.40 | +1.39% | [−7.64, +63.34] | 1.26e-01 | 1.60e-01 |
| Total CM (night+day) / user (₹) | ITT | 311.97 | 326.13 | −14.16 | −4.34% | [−20.32, −8.06] | 8.43e-06 | 1.31e-05 |
| Night repeat rate (converters) | Cond. | 88.11% | 83.26% | +4.85 pp | +5.83% | [+3.41, +6.30] | 5.15e-11 | 1.20e-10 |
| Night AOV (₹) | Cond. | 475.54 | 474.54 | +0.99 | +0.21% | [−4.21, +6.20] | 7.07e-01 | 7.07e-01 |
| Avg delivery fee charged (₹) | Cond. | 0.00 | 25.00 | −25.00 | −100.0% | [−25.00, −25.00] | 0.00 | 0.00 |
| Night CM pre-store / order (₹) | Cond. | 37.26 | 61.99 | −24.73 | −39.89% | [−25.85, −23.55] | 0.00 | 0.00 |
| Night CM loaded / order (₹) | Cond. | −32.91 | −8.31 | −24.60 | −295.8% | [−25.88, −23.27] | 9.31e-299 | 4.34e-298 |

---

## 3. Novelty Effect Decay (Weekly Lift: W09–W16)

| Week | Free Conv % | Ctrl Conv % | Free Orders/User | Ctrl Orders/User | **Order Lift %** | Free CM/Ord (₹) | Ctrl CM/Ord (₹) | Day Lift % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| W09 (L+1) | 8.57% | 6.61% | 0.1084 | 0.0794 | **+36.57%** | −29.14 | −4.93 | +0.47% |
| W10 (L+2) | 8.14% | 6.75% | 0.1003 | 0.0789 | **+27.19%** | −30.11 | −4.95 | −0.44% |
| W11 (L+3) | 7.67% | 7.09% | 0.0954 | 0.0851 | **+12.05%** | −31.31 | −5.98 | +0.42% |
| W12 (L+4) | 7.48% | 6.75% | 0.0904 | 0.0790 | **+14.42%** | −34.45 | −11.55 | +0.92% |
| W13 (L+5) | 7.31% | 6.78% | 0.0883 | 0.0801 | **+10.19%** | −35.71 | −10.39 | +2.66% |
| W14 (L+6) | 7.54% | 6.89% | 0.0917 | 0.0815 | **+12.51%** | −32.70 | −8.57 | +0.07% |
| W15 (L+7) | 7.19% | 6.77% | 0.0880 | 0.0819 | **+7.47%** | −35.69 | −10.48 | +4.19% |
| W16 (L+8) | 6.92% | 7.17% | 0.0842 | 0.0843 | **−0.03%** | −35.68 | −9.66 | −0.53% |

- **First half (L+1 to L+4):** **+22.37%** lift in night orders/user.
- **Second half (L+5 to L+8):** **+7.46%** lift in night orders/user.
- **Week 8 (L+8):** **−0.03%** — the treatment effect vanished completely.

## 4. Experiment Decision
**SHIP CONTROL (END FREE DELIVERY).** Statistical significance on pooled volume (+14.85%, *p* = 1.66e-10) masks two fatal commercial realities: (1) it was a decaying novelty spike, and (2) every free-delivery order destroyed an extra ₹24.60 of margin with zero statistically significant daytime halo (+0.95%, *p* = 0.275).
