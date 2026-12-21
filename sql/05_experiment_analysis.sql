-- =============================================================================
-- Zippto Night Owl Analytics — 05_experiment_analysis.sql (PostgreSQL 14+)
-- Randomization balance, ITT treatment effects, weekly novelty effect,
-- and causal daytime spillover analysis.
-- =============================================================================

SET search_path TO night_owl;

-- 1. Randomization & city distribution check
SELECT
    ea.experiment_group,
    c.city,
    COUNT(*) AS assigned_users
FROM experiment_assignment ea
JOIN customers c ON ea.customer_id = c.customer_id
GROUP BY ea.experiment_group, c.city
ORDER BY c.city, ea.experiment_group DESC;

-- 2. User-level ITT summary (baseline W1-W8 + post-launch W9-W16)
WITH user_agg AS (
    SELECT
        ea.customer_id,
        ea.experiment_group,
        COUNT(*) FILTER (WHERE o.since_launch = FALSE) AS pre_orders,
        COALESCE(SUM(o.gmv) FILTER (WHERE o.since_launch = FALSE), 0) AS pre_gmv,
        COUNT(*) FILTER (WHERE o.since_launch = TRUE AND o.is_night = TRUE) AS night_orders,
        COALESCE(SUM(o.gmv) FILTER (WHERE o.since_launch = TRUE AND o.is_night = TRUE), 0) AS night_gmv,
        COALESCE(SUM(o.net_revenue) FILTER (WHERE o.since_launch = TRUE AND o.is_night = TRUE), 0) AS night_net_rev,
        COALESCE(SUM(o.contribution_margin) FILTER (WHERE o.since_launch = TRUE AND o.is_night = TRUE), 0) AS night_cm,
        COUNT(*) FILTER (WHERE o.since_launch = TRUE AND o.is_night = FALSE) AS day_orders,
        COALESCE(SUM(o.gmv) FILTER (WHERE o.since_launch = TRUE AND o.is_night = FALSE), 0) AS day_gmv
    FROM experiment_assignment ea
    LEFT JOIN orders_cleaned o ON ea.customer_id = o.customer_id
    GROUP BY ea.customer_id, ea.experiment_group
)
SELECT
    experiment_group,
    COUNT(*) AS assigned_users,
    ROUND(AVG(pre_orders)::NUMERIC, 4) AS avg_pre_orders,
    ROUND(AVG(pre_gmv)::NUMERIC, 2) AS avg_pre_gmv,
    ROUND(100.0 * AVG(CASE WHEN night_orders >= 1 THEN 1 ELSE 0 END), 2) AS night_conversion_pct,
    ROUND(AVG(night_orders)::NUMERIC, 4) AS night_orders_per_user,
    ROUND(AVG(night_gmv)::NUMERIC, 2) AS night_gmv_per_user,
    ROUND(AVG(night_net_rev)::NUMERIC, 2) AS night_net_rev_per_user,
    ROUND(AVG(night_cm)::NUMERIC, 2) AS night_cm_per_user,
    ROUND(AVG(day_orders)::NUMERIC, 4) AS day_orders_per_user,
    ROUND(AVG(day_gmv)::NUMERIC, 2) AS day_gmv_per_user
FROM user_agg
GROUP BY experiment_group
ORDER BY experiment_group DESC;

-- 3. Weekly novelty-effect analysis (Weeks 9-16 / L+1 to L+8)
WITH assigned_counts AS (
    SELECT experiment_group, COUNT(*) AS n_users
    FROM experiment_assignment
    GROUP BY experiment_group
)
SELECT
    o.week_num,
    o.post_launch_week,
    o.experiment_group,
    COUNT(*) AS night_orders,
    COUNT(DISTINCT o.customer_id) AS active_night_users,
    ROUND(100.0 * COUNT(DISTINCT o.customer_id) / ac.n_users, 3) AS weekly_conv_pct,
    ROUND(COUNT(*)::NUMERIC / ac.n_users, 4) AS weekly_orders_per_user,
    ROUND(AVG(o.gmv)::NUMERIC, 2) AS aov,
    ROUND(AVG(o.contribution_margin)::NUMERIC, 2) AS cm_per_order,
    ROUND(SUM(o.contribution_margin)::NUMERIC / ac.n_users, 2) AS night_cm_per_user
FROM orders_cleaned o
JOIN assigned_counts ac ON o.experiment_group = ac.experiment_group
WHERE o.since_launch = TRUE
  AND o.is_night = TRUE
GROUP BY o.week_num, o.post_launch_week, o.experiment_group, ac.n_users
ORDER BY o.week_num, o.experiment_group DESC;
