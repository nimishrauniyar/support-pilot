# Disk Full

## Symptoms

- PostgreSQL logs `No space left on device`.
- Writes, checkpoints, backups, or temporary-file operations fail.

## Likely causes

- Data, WAL, logs, backups, or temporary files filled the filesystem.
- Replication slots retain WAL that cannot be recycled.
- A query creates large temporary sort or hash files.

## Diagnostic commands

```sh
df -h
du -sh "$PGDATA"/*
```

```sql
SELECT slot_name, active, restart_lsn FROM pg_replication_slots;
SELECT datname, temp_files, temp_bytes FROM pg_stat_database;
```

## Fix steps

1. Stop nonessential disk growth and identify the largest safe-to-remove files.
2. Archive or rotate old logs and backups according to retention policy.
3. Resolve abandoned replication slots only after confirming they are unused.
4. Expand storage if normal data growth requires it, then review monitoring thresholds.
