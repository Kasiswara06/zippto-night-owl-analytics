-- =============================================================================
-- Zippto Night Owl Analytics — 02_data_cleaning.sql (PostgreSQL 14+)
-- Reproducible ETL:
--   1. City normalization (13 raw spellings -> 4 canonical cities)
--   2. Selective UTC -> IST conversion ('legacy_pos' / trailing 'Z' only)
--   3. Deduplication by order_id (prefer native IST 'app' record)
--   4. Test order removal (is_test = TRUE)
--   5. Refund separation & '-R' linking to original order_id
--   6. Full store-night cost ledger (16 stores x 56 nights = 896 store-nights)
--   7. Populate orders_cleaned with unit economics & experiment assignment
-- =============================================================================

SET search_path TO night_owl;

TRUNCATE TABLE refunds, store_night_costs, orders_cleaned;

-- Reusable helper CTE logic materialized via temp table for clarity
DROP TABLE IF EXISTS tmp_orders_dedup;
CREATE TEMP TABLE tmp_orders_dedup AS
WITH normalized AS (
    SELECT
        r.order_id,
        r.customer_id,
        r.store_id,
        r.rider_id,
        r.city AS city_raw,
        CASE LOWER(TRIM(r.city))
            WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bangalore' THEN 'Bengaluru'
            WHEN 'blr'       THEN 'Bengaluru'
            WHEN 'mumbai'    THEN 'Mumbai'
            WHEN 'bombay'    THEN 'Mumbai'
            WHEN 'gurugram'  THEN 'Gurugram'
            WHEN 'gurgaon'   THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad'
            WHEN 'hyd'       THEN 'Hyderabad'
            ELSE NULL
        END AS city,
        -- Selective timezone conversion: ONLY convert UTC ('legacy_pos' or trailing 'Z')
        CASE
            WHEN r.source_system = 'legacy_pos' OR r.created_at LIKE '%Z'
                THEN (r.created_at::TIMESTAMPTZ AT TIME ZONE 'Asia/Kolkata')
            ELSE r.created_at::TIMESTAMP
        END AS created_at_ist,
        (r.source_system = 'legacy_pos' OR r.created_at LIKE '%Z') AS was_utc,
        r.source_system,
        r.status,
        r.gmv,
        r.discount,
        r.delivery_fee,
        r.promo_code,
        r.promised_minutes,
        r.delivered_minutes,
        r.is_test,
        ROW_NUMBER() OVER (
            PARTITION BY r.order_id
            ORDER BY CASE WHEN r.source_system = 'app' THEN 0 ELSE 1 END,
                     r.created_at ASC
        ) AS rn
    FROM orders_raw r
)
SELECT *
FROM normalized
WHERE rn = 1;

-- Populate refunds table (exclude test rows; strip '-R' suffix to link original order)
INSERT INTO refunds (
    refund_order_id, orig_order_id, customer_id, store_id, city,
    refund_created_ist, refund_amount, is_matched
)
SELECT
    d.order_id AS refund_order_id,
    REGEXP_REPLACE(d.order_id, '-R$', '') AS orig_order_id,
    d.customer_id,
    d.store_id,
    d.city,
    d.created_at_ist AS refund_created_ist,
    ABS(d.gmv) AS refund_amount,
    EXISTS (
        SELECT 1
        FROM tmp_orders_dedup orig
        WHERE orig.order_id = REGEXP_REPLACE(d.order_id, '-R$', '')
          AND orig.is_test = FALSE
          AND orig.status = 'DELIVERED'
    ) AS is_matched
FROM tmp_orders_dedup d
WHERE d.is_test = FALSE
  AND d.status = 'REFUNDED';

-- Build complete store-night cost ledger (includes zero-order store-nights!)
INSERT INTO store_night_costs (
    store_id, order_date, city, night_orders, night_store_cost,
    zero_order_night, cost_per_order_allocated
)
WITH date_spine AS (
    SELECT generate_series(DATE '2026-08-03', DATE '2026-11-22', INTERVAL '1 day')::DATE AS order_date
),
night_grid AS (
    SELECT s.store_id, s.city, ds.order_date
    FROM stores s
    CROSS JOIN date_spine ds
    WHERE s.night_enabled = TRUE
      AND ds.order_date >= DATE '2026-09-28'
),
night_counts AS (
    SELECT store_id,
           created_at_ist::DATE AS order_date,
           COUNT(*) AS night_orders
    FROM tmp_orders_dedup
    WHERE is_test = FALSE
      AND status = 'DELIVERED'
      AND created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
      AND EXTRACT(HOUR FROM created_at_ist) >= 0
      AND EXTRACT(HOUR FROM created_at_ist) < 4
    GROUP BY store_id, created_at_ist::DATE
)
SELECT
    g.store_id,
    g.order_date,
    g.city,
    COALESCE(nc.night_orders, 0) AS night_orders,
    2300.00 AS night_store_cost,
    (COALESCE(nc.night_orders, 0) = 0) AS zero_order_night,
    CASE
        WHEN COALESCE(nc.night_orders, 0) > 0
            THEN 2300.00 / nc.night_orders
        ELSE NULL
    END AS cost_per_order_allocated
FROM night_grid g
LEFT JOIN night_counts nc
  ON g.store_id = nc.store_id AND g.order_date = nc.order_date;

-- Populate orders_cleaned (delivered, non-test, deduplicated, enriched with costs & refunds)
INSERT INTO orders_cleaned (
    order_id, customer_id, store_id, rider_id, city, city_raw,
    created_at_ist, order_date, hour_ist, week_num, post_launch_week,
    is_night, day_part, since_launch, was_utc,
    gmv, discount, delivery_fee, promo_code, promised_minutes, delivered_minutes,
    is_on_time, refund_gmv, net_gmv,
    goods_revenue, delivery_revenue, net_revenue,
    rider_cost, packaging_cost, night_store_cost_allocated,
    cm_before_store_cost, contribution_margin, experiment_group
)
WITH refund_agg AS (
    SELECT orig_order_id AS order_id,
           SUM(refund_amount) AS refund_gmv
    FROM refunds
    WHERE is_matched = TRUE
    GROUP BY orig_order_id
)
SELECT
    d.order_id,
    d.customer_id,
    d.store_id,
    d.rider_id,
    d.city,
    d.city_raw,
    d.created_at_ist,
    d.created_at_ist::DATE AS order_date,
    EXTRACT(HOUR FROM d.created_at_ist)::INTEGER AS hour_ist,
    ((d.created_at_ist::DATE - DATE '2026-08-03') / 7) + 1 AS week_num,
    CASE
        WHEN d.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
            THEN (((d.created_at_ist::DATE - DATE '2026-08-03') / 7) + 1) - 8
        ELSE 0
    END AS post_launch_week,
    (EXTRACT(HOUR FROM d.created_at_ist) >= 0 AND EXTRACT(HOUR FROM d.created_at_ist) < 4) AS is_night,
    CASE
        WHEN EXTRACT(HOUR FROM d.created_at_ist) >= 0 AND EXTRACT(HOUR FROM d.created_at_ist) < 4
            THEN 'Night'
        ELSE 'Day'
    END AS day_part,
    (d.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS since_launch,
    d.was_utc,
    d.gmv,
    d.discount,
    d.delivery_fee,
    d.promo_code,
    d.promised_minutes,
    d.delivered_minutes,
    (d.delivered_minutes <= d.promised_minutes) AS is_on_time,
    COALESCE(ra.refund_gmv, 0.00) AS refund_gmv,
    d.gmv - COALESCE(ra.refund_gmv, 0.00) AS net_gmv,
    (d.gmv - d.discount) * 0.22 AS goods_revenue,
    d.delivery_fee AS delivery_revenue,
    ((d.gmv - d.discount) * 0.22) + d.delivery_fee AS net_revenue,
    hc.rider_cost_per_order AS rider_cost,
    7.00 AS packaging_cost,
    CASE
        WHEN d.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
         AND EXTRACT(HOUR FROM d.created_at_ist) < 4
            THEN COALESCE(snc.cost_per_order_allocated, 0.0)
        ELSE 0.0
    END AS night_store_cost_allocated,
    (((d.gmv - d.discount) * 0.22) + d.delivery_fee) - hc.rider_cost_per_order - 7.00 AS cm_before_store_cost,
    (((d.gmv - d.discount) * 0.22) + d.delivery_fee) - hc.rider_cost_per_order - 7.00
        - CASE
              WHEN d.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00'
               AND EXTRACT(HOUR FROM d.created_at_ist) < 4
                  THEN COALESCE(snc.cost_per_order_allocated, 0.0)
              ELSE 0.0
          END AS contribution_margin,
    ea.experiment_group
FROM tmp_orders_dedup d
LEFT JOIN refund_agg ra
  ON d.order_id = ra.order_id
JOIN hourly_costs hc
  ON EXTRACT(HOUR FROM d.created_at_ist)::INTEGER = hc.hour
LEFT JOIN store_night_costs snc
  ON d.store_id = snc.store_id
 AND d.created_at_ist::DATE = snc.order_date
LEFT JOIN experiment_assignment ea
  ON d.customer_id = ea.customer_id
WHERE d.is_test = FALSE
  AND d.status = 'DELIVERED';

DROP TABLE IF EXISTS tmp_orders_dedup;
