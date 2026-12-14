"""SQL used by the read-only SupportPilot dashboard."""

# Checks that PostgreSQL is reachable before the dashboard reports itself healthy.
HEALTH_CHECK = "SELECT 1 AS ok"

# Shows the most frequent normalized error signatures, with recent incidents first on ties.
TOP_ERROR_GROUPS = """
SELECT id, category, signature, count, first_seen, last_seen
FROM error_groups
ORDER BY count DESC, last_seen DESC
LIMIT %s
"""

# Buckets raw events by hour and category so the UI can plot incident volume over time.
ERROR_TREND = """
SELECT date_trunc('hour', ts) AS hour, category, COUNT(*) AS count
FROM log_events
WHERE ts >= NOW() - make_interval(hours => %s)
GROUP BY hour, category
ORDER BY hour, category
"""

# Lists recent slow-query events while preserving the raw PostgreSQL evidence.
SLOW_QUERIES = """
SELECT ts, level, message, raw_line
FROM log_events
WHERE category = 'slow_query'
ORDER BY ts DESC
LIMIT %s
"""

# Reads the most recent system-health snapshot collected from the database host.
LATEST_METRICS = """
SELECT ts, disk_used_pct, mem_used_pct, connections
FROM system_metrics
ORDER BY ts DESC
LIMIT 1
"""

# Fetches one grouped error before grounding an RCA response in matching runbooks.
ERROR_GROUP_BY_ID = """
SELECT id, category, signature, count, first_seen, last_seen
FROM error_groups
WHERE id = %s
"""
