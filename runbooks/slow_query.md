# Slow Query

## Symptoms

- PostgreSQL logs `duration:` entries above the configured slow-query threshold.
- Requests are slow and database CPU, I/O, or lock wait time rises.

## Likely causes

- A missing or unused index causes a sequential scan.
- A query returns or sorts more rows than required.
- Lock waits, stale statistics, or disk pressure delay the query.

## Diagnostic commands

```sql
EXPLAIN (ANALYZE, BUFFERS) SELECT ...;
SELECT pid, wait_event_type, wait_event, query FROM pg_stat_activity WHERE state = 'active';
ANALYZE;
```

## Fix steps

1. Capture the exact slow statement and run `EXPLAIN (ANALYZE, BUFFERS)` in a safe environment.
2. Add or adjust an index only when the plan shows it will help.
3. Reduce scanned rows with selective predicates, limits, and pagination.
4. Refresh statistics and investigate blocking if the plan is reasonable but waits are high.
