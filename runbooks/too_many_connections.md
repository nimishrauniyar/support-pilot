# Too Many Connections

## Symptoms

- PostgreSQL logs `sorry, too many clients already` or `remaining connection slots are reserved`.
- New application requests fail while existing sessions may continue.

## Likely causes

- Application connection pools are too large or do not return connections.
- A traffic spike exceeds `max_connections`.
- Long-running sessions keep connections checked out.

## Diagnostic commands

```sql
SHOW max_connections;
SELECT state, count(*) FROM pg_stat_activity GROUP BY state;
SELECT usename, application_name, state, count(*)
FROM pg_stat_activity GROUP BY usename, application_name, state ORDER BY count(*) DESC;
```

## Fix steps

1. Identify the application or pool with the most sessions.
2. Fix connection leaks and set a sensible pool maximum plus idle timeout.
3. Terminate only confirmed idle, safe-to-close sessions if immediate recovery is needed.
4. Increase `max_connections` only after checking memory capacity; prefer pooling for sustained load.
