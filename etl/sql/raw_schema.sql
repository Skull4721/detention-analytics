-- Landing zone for the ETL. dbt reads from here and builds the analytics schema.
-- Full refresh on every run (TRUNCATE + COPY in one transaction), so re-running is safe.

CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.facilities (
    facility_id        TEXT PRIMARY KEY,
    name               TEXT NOT NULL,
    facility_type      TEXT NOT NULL,
    lat                DOUBLE PRECISION NOT NULL,
    lon                DOUBLE PRECISION NOT NULL,
    geofence_radius_m  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.customers (
    customer_id    TEXT PRIMARY KEY,
    customer_name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.drivers (
    driver_id    TEXT PRIMARY KEY,
    driver_name  TEXT NOT NULL,
    hire_date    DATE
);

CREATE TABLE IF NOT EXISTS raw.loads (
    load_id               TEXT PRIMARY KEY,
    customer_id           TEXT NOT NULL,
    driver_id             TEXT NOT NULL,
    pickup_facility_id    TEXT NOT NULL,
    pickup_appt           TIMESTAMPTZ NOT NULL,
    delivery_facility_id  TEXT NOT NULL,
    delivery_appt         TIMESTAMPTZ NOT NULL,
    linehaul_rate         NUMERIC(10, 2)
);

CREATE TABLE IF NOT EXISTS raw.invoices (
    invoice_id        TEXT PRIMARY KEY,
    load_id           TEXT NOT NULL,
    stop_type         TEXT NOT NULL,
    detention_billed  NUMERIC(10, 2) NOT NULL,
    invoice_date      DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.stop_visits (
    visit_id         INTEGER PRIMARY KEY,
    driver_id        TEXT NOT NULL,
    facility_id      TEXT NOT NULL,
    arrival_ts       TIMESTAMPTZ NOT NULL,
    departure_ts     TIMESTAMPTZ NOT NULL,
    ping_count       INTEGER NOT NULL,
    max_gap_minutes  DOUBLE PRECISION NOT NULL,
    confidence       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS raw.ping_quarantine (
    driver_id  TEXT,
    ts         TIMESTAMPTZ,
    lat        DOUBLE PRECISION,
    lon        DOUBLE PRECISION,
    speed_mph  DOUBLE PRECISION,
    reason     TEXT NOT NULL
);

-- One row per ETL run; dbt reads the latest for data-quality SLAs.
CREATE TABLE IF NOT EXISTS raw.etl_runs (
    run_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    raw_pings     INTEGER NOT NULL,
    clean_pings   INTEGER NOT NULL,
    quarantined   INTEGER NOT NULL,
    visits        INTEGER NOT NULL
);
