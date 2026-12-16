# SupportPilot

[![CI](https://github.com/nimishrauniyar/support-pilot/actions/workflows/ci.yml/badge.svg)](https://github.com/nimishrauniyar/support-pilot/actions/workflows/ci.yml)

SupportPilot is an AI-assisted incident-triage project for PostgreSQL. It collects logs and host metrics, groups errors, stores incident data, presents a FastAPI dashboard, and uses local runbooks plus Gemini for context-grounded troubleshooting guidance.

It is a learning project designed to be easy to explain: each part has one focused job, configuration comes from environment variables, and the full local stack runs with Docker Compose.

## Project layout

```text
collector/           POSIX shell scripts that collect logs and metrics
parser/              Python code that parses and groups PostgreSQL errors
api/                 FastAPI dashboard application
rag/                 Runbook indexing, retrieval, and Gemini integration
runbooks/            Markdown troubleshooting knowledge articles
tests/               pytest test suite
docker/              Docker-related project files
.github/workflows/   GitHub Actions workflows
scripts/             Local developer utilities
logs/                PostgreSQL logs written by Docker (ignored by Git)
data/                Timestamped collector reports and its saved log offset
```

## Architecture

```mermaid
flowchart LR
    Browser[Browser dashboard] --> API[FastAPI API]
    API --> DB[(PostgreSQL)]
    API --> Chroma[(ChromaDB runbook index)]
    API --> Gemini[Gemini API]
    Runbooks[Markdown runbooks] --> Indexer[RAG indexer]
    Indexer --> Chroma
    Collector[POSIX collector / cron] --> Logs[PostgreSQL logs]
    Collector --> Reports[data collection reports]
    Logs --> Parser[Python parser]
    Reports --> Parser
    Parser --> DB
```

## Prerequisites

- Docker Desktop with Docker Compose
- Python 3.11

This guide uses the current Compose command, `docker compose`. If your installation only provides the legacy `docker-compose` command (as on this Mac), replace `docker compose` with `docker-compose` in the commands below.

Create the project-local environment and install the declared dependencies before running Python commands:

```sh
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Configure and run PostgreSQL

1. Create a local environment file and choose a password:

   ```sh
   cp .env.example .env
   ```

   Edit `.env` and replace `POSTGRES_PASSWORD=change-me-before-running` before starting the stack. The file is ignored by Git.

2. Start PostgreSQL 16:

   ```sh
   docker compose up -d
   ```

3. Verify that it is ready:

   ```sh
   docker compose exec postgres pg_isready -U supportpilot -d supportpilot
   docker compose logs postgres
   ```

PostgreSQL writes collected log files to `./logs`. The directory is intentionally ignored so generated logs and credentials never enter Git.

## Generate test incidents

With the database running, run:

```sh
sh scripts/generate_faults.sh
```

The script deliberately creates failed password attempts, a query slower than 500 ms, a deadlock, and connection exhaustion. It only targets the local `postgres` service defined in this repository. The connection test temporarily opens more sessions than PostgreSQL allows and may take a few seconds.

Verify the events in the mounted log files:

```sh
ls -la logs
# Logs are ignored by Git, so tell ripgrep to search ignored files too.
rg --no-ignore 'password authentication failed|duration:|deadlock detected|too many clients' logs
```

## Collect logs and system health

`collector/collect.sh` is a POSIX-shell script intended to run on the Linux PostgreSQL host. It needs `psql`, `free`, and standard system commands such as `df`, `ps`, and `tail`. On every successful run it creates a timestamped report in `./data`, containing only PostgreSQL log bytes written since the previous successful run, disk usage, memory in MiB, the five highest-CPU processes, and the active database-connection count.

The script reads `.env` itself, which makes it suitable for cron's minimal environment. Run it after PostgreSQL is available:

```sh
sh collector/collect.sh
ls -la data
```

Run it a second time without new database activity to verify that the report says `No new PostgreSQL log bytes.`. If a command, the database connection, or the configured log directory fails, the script exits non-zero and does not advance its saved log offset.

Example crontab entry (replace `/absolute/path/to/SupportPilot`):

```cron
*/5 * * * * cd /absolute/path/to/SupportPilot && /bin/sh collector/collect.sh >> /absolute/path/to/SupportPilot/collector-cron.log 2>&1
```

## Parse and store incidents

Create the PostgreSQL tables and indexes once, then parse collector reports into them:

```sh
set -a
. ./.env
set +a
PGPASSWORD="$POSTGRES_PASSWORD" psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f schema.sql
.venv/bin/python -m parser.parse_logs
```

`parser/parse_logs.py` reads `data/collection-*.log` by default. It extracts PostgreSQL log lines with a regex, classifies each line, saves raw events in `log_events`, and upserts normalized summaries in `error_groups`. It also stores the collector's disk, memory, and connection snapshot in `system_metrics`. Pass individual reports to parse only those files:

```sh
.venv/bin/python -m parser.parse_logs data/collection-YYYYMMDDTHHMMSSZ.log
```

The parser safely ignores a report that was already stored, so rerunning it does not inflate error counts. If you are updating an existing local database from an earlier version, reapply `schema.sql` once to add its idempotency index and rebuild the summaries:

```sh
docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < schema.sql
```

Verify the parser logic without a database:

```sh
.venv/bin/pytest
```

The parser uses `DATABASE_URL` when it is set. For the local Docker database it instead builds the connection from the existing `POSTGRES_*` values in `.env`, so the password is configured in one place.

## Run the Docker stack

Start PostgreSQL, the API, and the one-shot parser service together:

```sh
docker compose up --build
```

On a fresh database volume, PostgreSQL applies `schema.sql` automatically. The parser exits successfully when no collector report exists yet. After collecting a new report, run it again:

```sh
docker compose run --rm parser
```

Build the persistent local runbook index used by the API:

```sh
docker compose run --rm api python -m rag.index
```

Verify the running API at `http://127.0.0.1:8000/` and inspect services with `docker compose ps`. If you already have a local database volume from before this phase, apply the schema manually using the command in **Parse and store incidents**, or recreate the development volume with `docker compose down -v`.

## Run the dashboard API

After applying `schema.sql` and parsing at least one report, start the FastAPI dashboard:

```sh
.venv/bin/uvicorn api.main:app --reload
```

Open `http://127.0.0.1:8000/` for the no-build Chart.js dashboard. The JSON endpoints are `/health`, `/errors/top`, `/errors/trend`, `/queries/slow`, and `/metrics/latest`.

Verify the API and parser tests:

```sh
.venv/bin/pytest
```

## Index runbooks and analyze an error

Six Markdown runbooks in `runbooks/` cover connection exhaustion, deadlocks, slow queries, disk-full incidents, failed authentication, and out-of-memory pressure. Build their local vector index before requesting an analysis:

```sh
.venv/bin/python -m rag.index
```

Set `GEMINI_API_KEY` in `.env`, then use the dashboard's **Analyze** button or call:

```sh
curl -X POST http://127.0.0.1:8000/errors/1/analyze
```

The analysis retrieves the three most relevant runbook chunks, asks Gemini to use only that context, and returns `root_cause`, `suggested_fix`, and the retrieved runbook file names. When the runbooks do not support a conclusion, it returns `insufficient information`.

## Deploy to Amazon EC2

For a step-by-step Ubuntu EC2 deployment, including a restricted security group, Docker installation, configuration, and the collector cron job, see [docs/DEPLOY_EC2.md](docs/DEPLOY_EC2.md).

## Troubleshooting

- **Cannot open the dashboard:** Confirm EC2 security group port `8000` allows your current public IP, then run `docker compose ps` and `docker compose logs api`.
- **PostgreSQL is unhealthy:** Run `docker compose logs postgres`. On a disposable local deployment, `docker compose down -v` recreates the database and applies `schema.sql` again; it deletes stored database data.
- **Parser reports no files:** Run `sh collector/collect.sh` on the Linux host first, confirm `data/collection-*.log` exists, then run `docker compose run --rm parser`.
- **Collector fails from cron:** Check `collector-cron.log`, make sure `postgresql-client` and `free` are installed, and use absolute paths in the crontab line.
- **Analyze action is unavailable:** Run `docker compose run --rm api python -m rag.index`, set `GEMINI_API_KEY` in `.env`, and restart the API with `docker compose up -d api`.

## Limitations and future work

- This is a single-host learning deployment: it has no high availability, backups, TLS termination, authentication, or secret manager.
- The parser is manually rerun after each collection; add a scheduled parser worker or event-driven ingestion for hands-off operation.
- RAG uses local embeddings and a third-party Gemini API; add evaluation datasets, access controls, rate limits, and human approval before production remediation.
- Add alerting, structured PostgreSQL logging, database migrations, and HTTPS behind a reverse proxy for a production-ready service.

Stop the local stack when finished:

```sh
docker compose down
```
