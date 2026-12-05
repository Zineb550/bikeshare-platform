-- Operational metadata for the platform (run once by the Postgres container on
-- first start). Written by the collector and the scheduler, read by Grafana.

CREATE SCHEMA IF NOT EXISTS ops;

-- One row = one execution of one scheduler job.
CREATE TABLE IF NOT EXISTS ops.pipeline_runs (
    run_id           BIGSERIAL PRIMARY KEY,
    job              TEXT        NOT NULL,
    started_at       TIMESTAMPTZ NOT NULL,
    ended_at         TIMESTAMPTZ,
    status           TEXT        NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    duration_seconds DOUBLE PRECISION,
    rows_affected    BIGINT,
    error            TEXT
);
CREATE INDEX IF NOT EXISTS pipeline_runs_started_idx ON ops.pipeline_runs (started_at DESC);
CREATE INDEX IF NOT EXISTS pipeline_runs_job_idx ON ops.pipeline_runs (job, started_at DESC);

-- One row = one HTTP fetch of one GBFS feed by the collector.
CREATE TABLE IF NOT EXISTS ops.collector_fetches (
    fetch_id          BIGSERIAL PRIMARY KEY,
    feed              TEXT        NOT NULL,
    fetched_at        TIMESTAMPTZ NOT NULL,
    status            TEXT        NOT NULL CHECK (status IN ('saved', 'unchanged', 'failed')),
    latency_ms        DOUBLE PRECISION,
    bytes_received    BIGINT,
    stations          INTEGER,
    feed_last_updated BIGINT,
    saved_file        TEXT,
    error             TEXT
);
CREATE INDEX IF NOT EXISTS collector_fetches_time_idx ON ops.collector_fetches (fetched_at DESC);

-- One row = one dbt node (model or test) in one dbt invocation.
CREATE TABLE IF NOT EXISTS ops.dbt_test_results (
    result_id         BIGSERIAL PRIMARY KEY,
    run_id            BIGINT REFERENCES ops.pipeline_runs (run_id),
    invocation        TEXT        NOT NULL,
    recorded_at       TIMESTAMPTZ NOT NULL,
    unique_id         TEXT        NOT NULL,
    resource_type     TEXT        NOT NULL,
    status            TEXT,
    failures          BIGINT,
    execution_seconds DOUBLE PRECISION,
    message           TEXT
);
CREATE INDEX IF NOT EXISTS dbt_test_results_time_idx ON ops.dbt_test_results (recorded_at DESC);

-- One row = one source with the time of its newest data (refreshed after each publish).
CREATE TABLE IF NOT EXISTS ops.data_freshness (
    source         TEXT PRIMARY KEY,
    latest_data_at TIMESTAMPTZ,
    checked_at     TIMESTAMPTZ NOT NULL
);

-- One row = one station whose last_reported is stale in the latest snapshot.
CREATE TABLE IF NOT EXISTS ops.stale_stations (
    station_key               TEXT PRIMARY KEY,
    station_name              TEXT,
    last_reported_at_utc      TIMESTAMP,
    minutes_since_last_report DOUBLE PRECISION,
    recorded_at               TIMESTAMPTZ NOT NULL
);

-- Read-only role for Grafana.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'grafana_reader') THEN
        CREATE ROLE grafana_reader LOGIN PASSWORD 'grafana_reader';
    END IF;
END $$;
GRANT USAGE ON SCHEMA ops TO grafana_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA ops TO grafana_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA ops GRANT SELECT ON TABLES TO grafana_reader;
