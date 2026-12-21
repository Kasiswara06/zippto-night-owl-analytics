-- =============================================================================
-- Zippto Night Owl Analytics — 03_business_questions.sql (PostgreSQL 14+)
-- Separate executable queries answering ALL 12 business questions.
-- =============================================================================

SET search_path TO night_owl;

-- Q1: Delivered orders after cleaning across all 16 weeks
SELECT COUNT(*) AS delivered_orders_16_weeks
FROM orders_cleaned;

-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked
SELECT
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv)::NUMERIC, 2) AS gross_gmv,
    ROUND(SUM(refund_gmv)::NUMERIC, 2) AS refunded_gmv,
    ROUND(SUM(net_gmv)::NUMERIC, 2) AS net_gmv,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY city
ORDER BY city_rank;

-- Q3: Share of orders since launch that are night orders (%)
SELECT
    COUNT(*) FILTER (WHERE is_night = TRUE) AS night_orders,
    COUNT(*) AS total_orders_since_launch,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night = TRUE) / COUNT(*), 2) AS night_order_share_pct
FROM orders_cleaned
WHERE since_launch = TRUE;

-- Q4: Average order value (GMV) for night and day orders since launch
SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv)::NUMERIC, 2) AS aov_inr
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q5: On-time percentage (delivered_minutes <= promised_minutes) since launch
SELECT
    day_part,
    COUNT(*) AS orders,
    COUNT(*) FILTER (WHERE is_on_time = TRUE) AS on_time_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_on_time = TRUE) / COUNT(*), 2) AS on_time_pct
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q6: Contribution margin per order for night and day since launch
-- (includes rider cost, packaging cost, and full night store cost incl. zero-order store-nights)
WITH store_cost_total AS (
    SELECT SUM(night_store_cost) AS total_night_store_cost
    FROM store_night_costs
)
SELECT
    o.day_part,
    COUNT(*) AS orders,
    ROUND(AVG(o.net_revenue)::NUMERIC, 2) AS net_rev_per_order,
    ROUND(AVG(o.rider_cost)::NUMERIC, 2) AS rider_cost_per_order,
    ROUND(AVG(o.packaging_cost)::NUMERIC, 2) AS pkg_cost_per_order,
    ROUND(AVG(o.cm_before_store_cost)::NUMERIC, 2) AS cm_before_store_per_order,
    ROUND(
        CASE WHEN o.day_part = 'Night'
             THEN (SELECT total_night_store_cost FROM store_cost_total) / COUNT(*)
             ELSE 0 END::NUMERIC, 2
    ) AS night_store_cost_per_order,
    ROUND(AVG(o.contribution_margin)::NUMERIC, 2) AS cm_per_order,
    ROUND(SUM(o.contribution_margin)::NUMERIC, 2) AS total_cm_inr
FROM orders_cleaned o
WHERE o.since_launch = TRUE
GROUP BY o.day_part
ORDER BY o.day_part DESC;

-- Q7: City with the most negative contribution margin per night order
SELECT
    city,
    COUNT(*) AS night_orders,
    ROUND(AVG(cm_before_store_cost)::NUMERIC, 2) AS cm_before_store_per_order,
    ROUND(AVG(night_store_cost_allocated)::NUMERIC, 2) AS store_cost_per_order,
    ROUND(AVG(contribution_margin)::NUMERIC, 2) AS cm_per_night_order,
    ROUND(SUM(contribution_margin)::NUMERIC, 2) AS total_night_cm_inr
FROM orders_cleaned
WHERE since_launch = TRUE
  AND is_night = TRUE
GROUP BY city
ORDER BY cm_per_night_order ASC;

-- Q8: Night repeat rate (of customers with >=1 night order since launch, % with >=2)
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_cleaned
    WHERE since_launch = TRUE
      AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (Refunded GMV / Original GMV * 100) for night and day since launch
SELECT
    day_part,
    ROUND(SUM(gmv)::NUMERIC, 2) AS original_gmv,
    ROUND(SUM(refund_gmv)::NUMERIC, 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q10: Duplicate order rows removed (exact + normalized across city / UTC-IST)
SELECT
    COUNT(*) - COUNT(DISTINCT order_id) AS total_duplicate_rows_removed
FROM orders_raw;

-- Q11: Raw rows with timestamps stamped in UTC
SELECT
    COUNT(*) AS utc_raw_rows
FROM orders_raw
WHERE source_system = 'legacy_pos'
   OR created_at LIKE '%Z';

-- Q12: Experiment — night orders per assigned user (ITT denominator = ALL assigned users)
WITH arm_metrics AS (
    SELECT
        ea.experiment_group,
        COUNT(DISTINCT ea.customer_id) AS assigned_users,
        COUNT(o.order_id) AS night_orders,
        COUNT(o.order_id)::NUMERIC / COUNT(DISTINCT ea.customer_id) AS night_orders_per_user
    FROM experiment_assignment ea
    LEFT JOIN orders_cleaned o
      ON ea.customer_id = o.customer_id
     AND o.since_launch = TRUE
     AND o.is_night = TRUE
    GROUP BY ea.experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(
        100.0 * (
            MAX(CASE WHEN experiment_group = 'free_delivery' THEN night_orders_per_user END) OVER ()
            - MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER ()
        ) / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER (),
        2
    ) AS pct_lift_vs_control
FROM arm_metrics
ORDER BY experiment_group DESC;
