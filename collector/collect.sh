#!/bin/sh
# Collect one small, timestamped snapshot without rereading old PostgreSQL logs.
set -eu

fail() {
  echo "collect.sh: $1" >&2
  exit 1
}

project_dir=$(CDPATH='' cd "$(dirname "$0")/.." && pwd) || fail "could not find the project directory"

# Cron has a minimal environment, so load the project's local settings when present.
if [ -f "$project_dir/.env" ]; then
  set -a
  # shellcheck source=/dev/null
  . "$project_dir/.env"
  set +a
fi

POSTGRES_DB=${POSTGRES_DB:-supportpilot}
POSTGRES_USER=${POSTGRES_USER:-supportpilot}
POSTGRES_HOST=${POSTGRES_HOST:-127.0.0.1}
POSTGRES_PORT=${POSTGRES_PORT:-5432}
POSTGRES_LOG_DIR=${POSTGRES_LOG_DIR:-./logs}
COLLECTOR_DATA_DIR=${COLLECTOR_DATA_DIR:-./data}

case "$POSTGRES_LOG_DIR" in
  /*) log_dir=$POSTGRES_LOG_DIR ;;
  *) log_dir=$project_dir/$POSTGRES_LOG_DIR ;;
esac
case "$COLLECTOR_DATA_DIR" in
  /*) data_dir=$COLLECTOR_DATA_DIR ;;
  *) data_dir=$project_dir/$COLLECTOR_DATA_DIR ;;
esac

for command in awk df find free head mktemp ps psql sort tail wc; do
  command -v "$command" >/dev/null 2>&1 || fail "required command is missing: $command"
done

[ -d "$log_dir" ] || fail "PostgreSQL log directory does not exist: $log_dir"
mkdir -p "$data_dir" || fail "could not create data directory: $data_dir"
[ -n "${POSTGRES_PASSWORD:-}" ] || fail "POSTGRES_PASSWORD must be set in .env or the environment"
export PGPASSWORD="$POSTGRES_PASSWORD"

# PostgreSQL rotates logs, so a new filename starts at byte zero.
# PostgreSQL's timestamped filenames sort in the same order as their rotation time.
current_log=$(find "$log_dir" -type f -name '*.log' -print | sort | tail -n 1)
[ -n "$current_log" ] && [ -f "$current_log" ] || fail "no PostgreSQL .log files found in: $log_dir"
[ -r "$current_log" ] || fail "PostgreSQL log file is not readable: $current_log"

state_file=$data_dir/.postgres-log-offset
last_log=
last_offset=0
if [ -f "$state_file" ]; then
  if IFS='|' read -r saved_log saved_offset < "$state_file"; then
    case "$saved_offset" in
      ''|*[!0-9]*) fail "invalid saved log offset: $state_file" ;;
      *)
        last_log=$saved_log
        last_offset=$saved_offset
        ;;
    esac
  fi
fi

current_size=$(wc -c < "$current_log" | awk '{ print $1 }')
case "$current_size" in
  ''|*[!0-9]*) fail "could not read the size of: $current_log" ;;
esac

# A rotation or truncation means the saved byte position is no longer valid.
if [ "$current_log" != "$last_log" ] || [ "$current_size" -lt "$last_offset" ]; then
  last_offset=0
fi

report_tmp=$(mktemp "$data_dir/.collect-report.XXXXXX") || fail "could not create a temporary report"
process_tmp=$(mktemp "$data_dir/.collect-processes.XXXXXX") || fail "could not create a temporary process list"
state_tmp=$data_dir/.postgres-log-offset.$$
trap 'rm -f "$report_tmp" "$process_tmp" "$state_tmp"' 0 HUP INT TERM

# Write this separately so a ps failure cannot be hidden by a pipeline's final command.
ps -eo pid=,comm=,%cpu= > "$process_tmp" || fail "could not read process CPU usage"

active_connections=$(psql -X -q -A -t -v ON_ERROR_STOP=1 \
  -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "SELECT count(*) FROM pg_stat_activity WHERE state = 'active';") || fail "could not query active PostgreSQL connections"
case "$active_connections" in
  ''|*[!0-9]*) fail "unexpected active-connection count: $active_connections" ;;
esac

timestamp=$(date -u +%Y%m%dT%H%M%SZ)
output_file=$data_dir/collection-$timestamp.log

{
  printf 'SupportPilot collection: %s\n' "$timestamp"
  printf 'PostgreSQL log: %s\n' "$current_log"
  printf 'Collected bytes: %s through %s\n' "$last_offset" "$current_size"

  printf '\n[postgresql_new_log_lines]\n'
  if [ "$current_size" -eq "$last_offset" ]; then
    printf 'No new PostgreSQL log bytes.\n'
  else
    tail -c "+$((last_offset + 1))" "$current_log"
  fi

  printf '\n[disk_usage]\n'
  df -h "$project_dir"

  printf '\n[memory_mb]\n'
  free -m

  printf '\n[top_5_cpu_processes]\n'
  printf '%-8s %-25s %s\n' 'PID' 'COMMAND' '%CPU'
  sort -rk3,3 "$process_tmp" | head -n 5

  printf '\n[active_db_connections]\n%s\n' "$active_connections"
} > "$report_tmp"

# Append protects reports created in the same second; update state only after success.
cat "$report_tmp" >> "$output_file" || fail "could not write collection report: $output_file"
printf '%s|%s\n' "$current_log" "$current_size" > "$state_tmp" || fail "could not save the log offset"
mv "$state_tmp" "$state_file" || fail "could not update the log offset"

echo "Wrote collection report: $output_file"
