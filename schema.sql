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

-- A raw PostgreSQL line includes its timestamp and process ID, so it is stable evidence.
-- This cleanup lets an existing learning database safely adopt idempotent parsing.
DELETE FROM log_events AS duplicate
USING log_events AS original
WHERE duplicate.raw_line = original.raw_line
  AND duplicate.id > original.id;

-- Only errors, warnings, and slow-query duration logs are incident evidence.
-- Older reports may contain connection audits, startup logs, and error-detail continuations.
DELETE FROM log_events
WHERE category = 'other'
  AND level NOT IN ('ERROR', 'FATAL', 'PANIC', 'WARNING');

-- Triage views commonly filter by time and category.
CREATE INDEX IF NOT EXISTS log_events_ts_idx ON log_events (ts);
CREATE INDEX IF NOT EXISTS log_events_category_idx ON log_events (category);
CREATE UNIQUE INDEX IF NOT EXISTS log_events_raw_line_idx ON log_events (raw_line);
CREATE INDEX IF NOT EXISTS error_groups_category_idx ON error_groups (category);

-- error_groups is a summary of log_events, so rebuild it after the one-time cleanup above.
TRUNCATE error_groups RESTART IDENTITY;
WITH normalized_events AS (
    SELECT
        category,
        trim(regexp_replace(
            regexp_replace(
                regexp_replace(
                    regexp_replace(lower(message),
                        '\m[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\M', '<id>', 'gi'),
                    '\m(id|pid|process|transaction|session)[[:space:]]*=[^[:space:]]+', '\1=<id>', 'gi'),
                '\m[0-9]+(\.[0-9]+)?\M', '<number>', 'g'),
            '[[:space:]]+', ' ', 'g')) AS signature,
        ts
    FROM log_events
)
INSERT INTO error_groups (category, signature, count, first_seen, last_seen)
SELECT category, signature, COUNT(*), MIN(ts), MAX(ts)
FROM normalized_events
GROUP BY category, signature;
