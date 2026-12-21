-- =============================================================================
-- Zippto Night Owl Analytics — 06_customer_analysis.sql (PostgreSQL 14+)
-- Repeat-order distribution, observational cohort comparison (night vs
-- non-night), and city-level customer penetration.
-- =============================================================================

SET search_path TO night_owl;

-- 1. Night order frequency distribution per night customer (since launch)
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders_cleaned
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    CASE WHEN night_orders >= 5 THEN '5+' ELSE night_orders::TEXT END AS orders_bucket,
    COUNT(*) AS customers,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS share_pct
FROM cust_night
GROUP BY 1
ORDER BY MIN(night_orders);

-- 2. Observational cohort comparison: Night vs Non-Night customers
--    (includes W1-W8 pre-launch baseline to highlight selection bias!)
WITH night_users AS (
    SELECT DISTINCT customer_id
    FROM orders_cleaned
    WHERE since_launch = TRUE AND is_night = TRUE
),
user_stats AS (
    SELECT
        c.customer_id,
        c.city,
        CASE WHEN nu.customer_id IS NOT NULL THEN 'Night Customers' ELSE 'Non-Night Customers' END AS cohort,
        COUNT(o.order_id) FILTER (WHERE o.since_launch = FALSE) AS pre_orders,
        COALESCE(SUM(o.gmv) FILTER (WHERE o.since_launch = FALSE), 0) AS pre_gmv,
        COUNT(o.order_id) FILTER (WHERE o.since_launch = TRUE AND o.is_night = FALSE) AS day_orders,
        COALESCE(SUM(o.gmv) FILTER (WHERE o.since_launch = TRUE AND o.is_night = FALSE), 0) AS day_gmv,
        COUNT(o.order_id) FILTER (WHERE o.since_launch = TRUE AND o.is_night = TRUE) AS night_orders
    FROM customers c
    LEFT JOIN night_users nu ON c.customer_id = nu.customer_id
    LEFT JOIN orders_cleaned o ON c.customer_id = o.customer_id
    GROUP BY c.customer_id, c.city, 3
)
SELECT
    cohort,
    COUNT(*) AS customers,
    ROUND(AVG(pre_orders)::NUMERIC, 3) AS pre_orders_per_cust,
    ROUND(AVG(pre_gmv)::NUMERIC, 2) AS pre_gmv_per_cust,
    ROUND(AVG(day_orders)::NUMERIC, 3) AS post_day_orders_per_cust,
    ROUND(AVG(day_gmv)::NUMERIC, 2) AS post_day_gmv_per_cust,
    ROUND(100.0 * AVG(CASE WHEN day_orders >= 2 THEN 1 ELSE 0 END), 2) AS day_repeat_rate_pct,
    ROUND(AVG(night_orders)::NUMERIC, 3) AS night_orders_per_cust
FROM user_stats
GROUP BY cohort;

-- 3. City-level night customer penetration & repeat rate
WITH cust_city_night AS (
    SELECT
        c.city,
        c.customer_id,
        COUNT(o.order_id) AS night_orders
    FROM customers c
    LEFT JOIN orders_cleaned o
      ON c.customer_id = o.customer_id
     AND o.since_launch = TRUE
     AND o.is_night = TRUE
    GROUP BY c.city, c.customer_id
)
SELECT
    city,
    COUNT(*) AS total_customers,
    COUNT(*) FILTER (WHERE night_orders >= 1) AS night_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 1) / COUNT(*), 2) AS penetration_pct,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / NULLIF(COUNT(*) FILTER (WHERE night_orders >= 1), 0), 2) AS repeat_rate_pct
FROM cust_city_night
GROUP BY city
ORDER BY repeat_rate_pct DESC;
