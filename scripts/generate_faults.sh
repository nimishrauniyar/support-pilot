#!/bin/sh
# Create recognizable database incidents so later parser phases have real input.
set -eu

# Docker Desktop provides `docker compose`; the fallback also supports package-manager installs.
compose() {
  if docker compose version >/dev/null 2>&1; then
    docker compose "$@"
  else
    docker-compose "$@"
  fi
}

if ! compose ps --status running --services | grep -qx 'postgres'; then
  echo "PostgreSQL is not running. Start it with: docker compose up -d" >&2
  exit 1
fi

attempt=1
# shellcheck disable=SC2016 # These variables expand when this command runs inside the container.
while ! compose exec -T postgres sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' >/dev/null 2>&1; do
  if [ "$attempt" -ge 20 ]; then
    echo "PostgreSQL did not become ready within 20 seconds." >&2
    exit 1
  fi
  # Starting a fresh data directory takes a moment after the container is running.
  sleep 1
  attempt=$((attempt + 1))
done

psql_sql() {
  # shellcheck disable=SC2016 # The inner shell, not this script, receives the database settings.
  compose exec -T postgres sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"' \
    sh "$1"
}

hold_connection() {
  # Disable duration logging only in this disposable test session before holding it open.
  # shellcheck disable=SC2016 # The inner shell, not this script, receives the database settings.
  compose exec -T postgres sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" exec psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SET log_min_duration_statement = -1; SELECT pg_sleep(5);"' \
    >/dev/null 2>&1 || true
}

echo "1/4 Creating failed login entries..."
# TCP plus a wrong password makes PostgreSQL produce authentication failures.
attempt=1
while [ "$attempt" -le 3 ]; do
  # shellcheck disable=SC2016 # The PostgreSQL container expands its own environment variables.
  compose exec -T -e PGPASSWORD=incorrect-password postgres sh -c \
    'psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT 1"' \
    >/dev/null 2>&1 || true
  attempt=$((attempt + 1))
done

echo "2/4 Creating a slow query..."
psql_sql 'SELECT pg_sleep(1);' >/dev/null

echo "3/4 Creating a deadlock..."
psql_sql "CREATE TABLE IF NOT EXISTS fault_demo (id integer PRIMARY KEY, value text NOT NULL); INSERT INTO fault_demo (id, value) VALUES (1, 'one'), (2, 'two') ON CONFLICT (id) DO NOTHING;" >/dev/null

# Each transaction holds one row, then requests the row held by the other.
(psql_sql "BEGIN; UPDATE fault_demo SET value = 'first' WHERE id = 1; SELECT pg_sleep(1); UPDATE fault_demo SET value = 'first' WHERE id = 2; COMMIT;" >/dev/null 2>&1 || true) &
(psql_sql "BEGIN; UPDATE fault_demo SET value = 'second' WHERE id = 2; SELECT pg_sleep(1); UPDATE fault_demo SET value = 'second' WHERE id = 1; COMMIT;" >/dev/null 2>&1 || true) &
wait

echo "4/4 Opening more sessions than PostgreSQL allows..."
max_connections=$(psql_sql 'SHOW max_connections;' | awk 'NR == 3 { print $1 }')
case "$max_connections" in
  ''|*[!0-9]*)
    echo "Could not determine max_connections." >&2
    exit 1
    ;;
esac

session_count=$((max_connections + 5))
i=1
while [ "$i" -le "$session_count" ]; do
  # Keep successful clients overlapping long enough to exhaust the connection limit.
  hold_connection &
  i=$((i + 1))
done
wait

echo "Fault generation complete. Inspect ./logs for the resulting PostgreSQL events."
