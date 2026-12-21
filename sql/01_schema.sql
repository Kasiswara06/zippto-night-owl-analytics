-- =============================================================================
-- Zippto Night Owl Analytics — 01_schema.sql (PostgreSQL 14+)
-- Creates raw staging tables, dimension tables, cleaned analytical tables,
-- refunds table, and complete store-night cost ledger.
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS night_owl;
SET search_path TO night_owl;

-- 1. Raw staging table (mirrors data/raw/orders.csv verbatim)
DROP TABLE IF EXISTS orders_raw CASCADE;
CREATE TABLE orders_raw (
    order_id           TEXT        NOT NULL,
    customer_id        TEXT        NOT NULL,
    store_id           TEXT        NOT NULL,
    rider_id           TEXT        NOT NULL,
    city               TEXT        NOT NULL,
    created_at         TEXT        NOT NULL,   -- Mixed naive IST & ISO-8601 UTC ('Z')
    source_system      TEXT        NOT NULL,   -- 'app' (IST) | 'legacy_pos' (UTC)
    status             TEXT        NOT NULL,   -- 'DELIVERED' | 'CANCELLED' | 'REFUNDED'
    gmv                NUMERIC(12,2) NOT NULL,
    discount           NUMERIC(12,2) NOT NULL,
    delivery_fee       NUMERIC(10,2) NOT NULL,
    promo_code         TEXT,
    promised_minutes   INTEGER     NOT NULL,
    delivered_minutes  NUMERIC(6,2),
    is_test            BOOLEAN     NOT NULL
);

-- 2. Dimension tables
DROP TABLE IF EXISTS customers CASCADE;
CREATE TABLE customers (
    customer_id  TEXT PRIMARY KEY,
    city         TEXT NOT NULL,
    signup_date  DATE NOT NULL
);

DROP TABLE IF EXISTS stores CASCADE;
CREATE TABLE stores (
    store_id       TEXT PRIMARY KEY,
    city           TEXT NOT NULL,
    night_enabled  BOOLEAN NOT NULL
);

DROP TABLE IF EXISTS riders CASCADE;
CREATE TABLE riders (
    rider_id  TEXT PRIMARY KEY,
    city      TEXT NOT NULL
);

DROP TABLE IF EXISTS experiment_assignment CASCADE;
CREATE TABLE experiment_assignment (
    customer_id       TEXT PRIMARY KEY REFERENCES customers(customer_id),
    experiment_group  TEXT NOT NULL CHECK (experiment_group IN ('free_delivery', 'control')),
    assigned_at       DATE NOT NULL
);

DROP TABLE IF EXISTS hourly_costs CASCADE;
CREATE TABLE hourly_costs (
    hour                  INTEGER PRIMARY KEY CHECK (hour BETWEEN 0 AND 23),
    rider_cost_per_order  NUMERIC(10,2) NOT NULL
);

-- 3. Refunds table (linked to original order_id by stripping '-R' suffix)
DROP TABLE IF EXISTS refunds CASCADE;
CREATE TABLE refunds (
    refund_order_id      TEXT PRIMARY KEY,
    orig_order_id        TEXT NOT NULL,
    customer_id          TEXT NOT NULL,
    store_id             TEXT NOT NULL,
    city                 TEXT NOT NULL,
    refund_created_ist   TIMESTAMP NOT NULL,
    refund_amount        NUMERIC(12,2) NOT NULL CHECK (refund_amount >= 0),
    is_matched           BOOLEAN NOT NULL DEFAULT FALSE
);

-- 4. Complete store-night ledger (every night-enabled store x every night since launch)
DROP TABLE IF EXISTS store_night_costs CASCADE;
CREATE TABLE store_night_costs (
    store_id                   TEXT NOT NULL REFERENCES stores(store_id),
    order_date                 DATE NOT NULL,
    city                       TEXT NOT NULL,
    night_orders               INTEGER NOT NULL DEFAULT 0,
    night_store_cost           NUMERIC(10,2) NOT NULL DEFAULT 2300.00,
    zero_order_night           BOOLEAN NOT NULL DEFAULT FALSE,
    cost_per_order_allocated   NUMERIC(12,4),
    PRIMARY KEY (store_id, order_date)
);

-- 5. Cleaned delivered orders (single source of truth for BI & SQL answers)
DROP TABLE IF EXISTS orders_cleaned CASCADE;
CREATE TABLE orders_cleaned (
    order_id                    TEXT PRIMARY KEY,
    customer_id                 TEXT NOT NULL REFERENCES customers(customer_id),
    store_id                    TEXT NOT NULL REFERENCES stores(store_id),
    rider_id                    TEXT NOT NULL REFERENCES riders(rider_id),
    city                        TEXT NOT NULL,
    city_raw                    TEXT NOT NULL,
    created_at_ist              TIMESTAMP NOT NULL,
    order_date                  DATE NOT NULL,
    hour_ist                    INTEGER NOT NULL CHECK (hour_ist BETWEEN 0 AND 23),
    week_num                    INTEGER NOT NULL,
    post_launch_week            INTEGER NOT NULL,
    is_night                    BOOLEAN NOT NULL,
    day_part                    TEXT NOT NULL,
    since_launch                BOOLEAN NOT NULL,
    was_utc                     BOOLEAN NOT NULL,
    gmv                         NUMERIC(12,2) NOT NULL,
    discount                    NUMERIC(12,2) NOT NULL,
    delivery_fee                NUMERIC(10,2) NOT NULL,
    promo_code                  TEXT,
    promised_minutes            INTEGER NOT NULL,
    delivered_minutes           NUMERIC(6,2) NOT NULL,
    is_on_time                  BOOLEAN NOT NULL,
    refund_gmv                  NUMERIC(12,2) NOT NULL DEFAULT 0.00,
    net_gmv                     NUMERIC(12,2) NOT NULL,
    goods_revenue               NUMERIC(12,4) NOT NULL,
    delivery_revenue            NUMERIC(10,2) NOT NULL,
    net_revenue                 NUMERIC(12,4) NOT NULL,
    rider_cost                  NUMERIC(10,2) NOT NULL,
    packaging_cost              NUMERIC(10,2) NOT NULL,
    night_store_cost_allocated  NUMERIC(12,4) NOT NULL DEFAULT 0.00,
    cm_before_store_cost        NUMERIC(12,4) NOT NULL,
    contribution_margin         NUMERIC(12,4) NOT NULL,
    experiment_group            TEXT REFERENCES experiment_assignment(experiment_group)
);

-- Analytical indexes
CREATE INDEX idx_orders_cleaned_launch_night ON orders_cleaned (since_launch, is_night);
CREATE INDEX idx_orders_cleaned_city         ON orders_cleaned (city);
CREATE INDEX idx_orders_cleaned_date         ON orders_cleaned (order_date);
CREATE INDEX idx_orders_cleaned_customer     ON orders_cleaned (customer_id);
CREATE INDEX idx_orders_cleaned_store_date   ON orders_cleaned (store_id, order_date);
CREATE INDEX idx_orders_cleaned_exp          ON orders_cleaned (experiment_group);
CREATE INDEX idx_orders_cleaned_week         ON orders_cleaned (week_num);
CREATE INDEX idx_refunds_orig_order_id       ON refunds (orig_order_id);

-- Example bulk load commands (adjust absolute paths for your local PostgreSQL server):
-- \copy night_owl.orders_raw            FROM 'data/raw/orders.csv'                CSV HEADER;
-- \copy night_owl.customers             FROM 'data/raw/customers.csv'             CSV HEADER;
-- \copy night_owl.stores                FROM 'data/raw/stores.csv'                CSV HEADER;
-- \copy night_owl.riders                FROM 'data/raw/riders.csv'                CSV HEADER;
-- \copy night_owl.experiment_assignment FROM 'data/raw/experiment_assignment.csv' CSV HEADER;
-- \copy night_owl.hourly_costs          FROM 'data/raw/cost_rider_by_hour.csv'    CSV HEADER;
