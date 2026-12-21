-- =============================================================================
-- Zippto Night Owl Analytics — 04_unit_economics.sql (PostgreSQL 14+)
-- Comprehensive profitability views: overall, city, hourly, store, weekly.
-- =============================================================================

SET search_path TO night_owl;

-- 1. Overall Night vs Day unit economics waterfall (since launch)
SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(SUM(gmv)::NUMERIC, 2) AS gmv,
    ROUND(SUM(discount)::NUMERIC, 2) AS discounts,
    ROUND(SUM(goods_revenue)::NUMERIC, 2) AS goods_revenue_22pct,
    ROUND(SUM(delivery_revenue)::NUMERIC, 2) AS delivery_revenue,
    ROUND(SUM(net_revenue)::NUMERIC, 2) AS net_revenue,
    ROUND(SUM(rider_cost)::NUMERIC, 2) AS rider_cost,
    ROUND(SUM(packaging_cost)::NUMERIC, 2) AS packaging_cost,
    ROUND(SUM(night_store_cost_allocated)::NUMERIC, 2) AS night_store_cost,
    ROUND(SUM(cm_before_store_cost)::NUMERIC, 2) AS cm_before_store,
    ROUND(SUM(contribution_margin)::NUMERIC, 2) AS contribution_margin,
    ROUND(AVG(contribution_margin)::NUMERIC, 2) AS cm_per_order
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY day_part;

-- 2. City x Day Part profitability (since launch)
SELECT
    city,
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv)::NUMERIC, 2) AS aov,
    ROUND(AVG(net_revenue)::NUMERIC, 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost)::NUMERIC, 2) AS rider_cost_per_order,
    ROUND(AVG(night_store_cost_allocated)::NUMERIC, 2) AS store_cost_per_order,
    ROUND(AVG(cm_before_store_cost)::NUMERIC, 2) AS cm_before_store_per_order,
    ROUND(AVG(contribution_margin)::NUMERIC, 2) AS cm_per_order,
    ROUND(SUM(contribution_margin)::NUMERIC, 2) AS total_cm
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY city, day_part
ORDER BY city, day_part DESC;

-- 3. Hourly profitability profile (00-23 IST, since launch)
SELECT
    hour_ist,
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv)::NUMERIC, 2) AS aov,
    ROUND(AVG(net_revenue)::NUMERIC, 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost)::NUMERIC, 2) AS rider_cost_per_order,
    ROUND(AVG(night_store_cost_allocated)::NUMERIC, 2) AS store_cost_per_order,
    ROUND(AVG(contribution_margin)::NUMERIC, 2) AS cm_per_order,
    ROUND(SUM(contribution_margin)::NUMERIC, 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1 ELSE 0 END), 2) AS on_time_pct
FROM orders_cleaned
WHERE since_launch = TRUE
GROUP BY hour_ist, day_part
ORDER BY hour_ist;

-- 4. Store-level night profitability (since launch)
SELECT
    store_id,
    city,
    COUNT(*) AS night_orders,
    ROUND(COUNT(*) / 56.0, 2) AS avg_orders_per_night,
    ROUND(AVG(net_revenue)::NUMERIC, 2) AS net_rev_per_order,
    ROUND(AVG(cm_before_store_cost)::NUMERIC, 2) AS cm_before_store_per_order,
    ROUND(AVG(night_store_cost_allocated)::NUMERIC, 2) AS store_cost_per_order,
    ROUND(AVG(contribution_margin)::NUMERIC, 2) AS cm_per_order,
    ROUND(SUM(contribution_margin)::NUMERIC, 2) AS total_cm
FROM orders_cleaned
WHERE since_launch = TRUE
  AND is_night = TRUE
GROUP BY store_id, city
ORDER BY cm_per_order ASC;

-- 5. Weekly margin trend (all 16 weeks)
SELECT
    week_num,
    day_part,
    COUNT(*) AS orders,
    ROUND(SUM(gmv)::NUMERIC, 2) AS gmv,
    ROUND(SUM(net_revenue)::NUMERIC, 2) AS net_revenue,
    ROUND(SUM(contribution_margin)::NUMERIC, 2) AS total_cm,
    ROUND(AVG(contribution_margin)::NUMERIC, 2) AS cm_per_order
FROM orders_cleaned
GROUP BY week_num, day_part
ORDER BY week_num, day_part DESC;

-- 6. Store-night ledger reconciliation check (zero-order nights included)
SELECT
    city,
    COUNT(*) AS store_nights,
    COUNT(*) FILTER (WHERE zero_order_night = TRUE) AS zero_order_nights,
    SUM(night_orders) AS total_night_orders,
    ROUND(SUM(night_store_cost)::NUMERIC, 2) AS total_store_cost_inr
FROM store_night_costs
GROUP BY city
ORDER BY city;
