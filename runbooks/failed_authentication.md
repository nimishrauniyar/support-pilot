# Failed Authentication

## Symptoms

- PostgreSQL logs `password authentication failed`.
- An application cannot open a database connection.

## Likely causes

- The password, username, host, port, or database name is wrong.
- The role is missing, expired, or lacks `LOGIN`.
- `pg_hba.conf` requires an authentication method the client does not use.

## Diagnostic commands

```sql
SELECT rolname, rolcanlogin, rolvaliduntil FROM pg_roles WHERE rolname = 'application_user';
SHOW hba_file;
```

```sh
psql -h DATABASE_HOST -U application_user -d DATABASE_NAME
```

## Fix steps

1. Confirm the deployed secret and connection settings without printing the secret in logs.
2. Verify the role has `LOGIN` and the intended password or certificate.
3. Review the matching `pg_hba.conf` rule and reload configuration after an approved change.
4. Rotate compromised credentials and update the application's secret store.
