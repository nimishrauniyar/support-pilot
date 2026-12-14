-- SupportPilot's small relational model keeps raw evidence and useful summaries.

CREATE TABLE IF NOT EXISTS log_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ts TIMESTAMPTZ NOT NULL,
    level TEXT NOT NULL,
    category TEXT NOT NULL,
    message TEXT NOT NULL,
    raw_line TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS error_groups (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category TEXT NOT NULL,
    signature TEXT NOT NULL,
    count BIGINT NOT NULL DEFAULT 0,
    first_seen TIMESTAMPTZ NOT NULL,
    last_seen TIMESTAMPTZ NOT NULL,
    CONSTRAINT error_groups_category_signature_key UNIQUE (category, signature)
);

CREATE TABLE IF NOT EXISTS system_metrics (
    ts TIMESTAMPTZ PRIMARY KEY,
    disk_used_pct NUMERIC(5,2),
    mem_used_pct NUMERIC(5,2),
    connections INTEGER
);

-- Triage views commonly filter by time and category.
CREATE INDEX IF NOT EXISTS log_events_ts_idx ON log_events (ts);
CREATE INDEX IF NOT EXISTS log_events_category_idx ON log_events (category);
CREATE INDEX IF NOT EXISTS error_groups_category_idx ON error_groups (category);
