# Out of Memory

## Symptoms

- The operating system kills PostgreSQL or logs show allocation failures.
- Queries fail during large sorts, hashes, maintenance, or connection spikes.

## Likely causes

- `work_mem` is too high for concurrent query count.
- Too many connections multiply per-session memory use.
- A large query plan or maintenance job exceeds available RAM.

## Diagnostic commands

```sh
free -m
ps -eo pid,comm,%mem,%cpu --sort=-%mem | head
```

```sql
SHOW work_mem;
SHOW maintenance_work_mem;
SELECT count(*) FROM pg_stat_activity;
```

## Fix steps

1. Check host memory pressure and reduce concurrent expensive work.
2. Lower `work_mem` to a safe per-operation value before increasing connections.
3. Use connection pooling and tune memory-heavy queries with `EXPLAIN (ANALYZE, BUFFERS)`.
4. Add RAM only after validating that configuration and workload limits are appropriate.
