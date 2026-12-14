# Deadlock

## Symptoms

- PostgreSQL logs `deadlock detected` and aborts one transaction.
- Users see a transaction error during concurrent writes.

## Likely causes

- Two transactions update the same rows in a different order.
- Long transactions hold row locks while making additional requests.

## Diagnostic commands

```sql
SELECT pid, usename, state, query, xact_start
FROM pg_stat_activity WHERE state <> 'idle' ORDER BY xact_start;
SELECT locktype, relation::regclass, mode, granted, pid
FROM pg_locks ORDER BY relation, pid;
```

## Fix steps

1. Read the deadlock log details to identify both statements and locked relations.
2. Change application transactions to lock rows in one consistent order.
3. Keep transactions short; do not wait on network calls while holding locks.
4. Retry the aborted transaction safely in the application.
