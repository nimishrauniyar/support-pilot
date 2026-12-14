"""Read-only FastAPI endpoints for SupportPilot's incident data."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote

import psycopg
from fastapi import FastAPI, HTTPException, Path as ApiPath, Query
from fastapi.responses import FileResponse
from psycopg.rows import dict_row

from api import queries
from rag import rca


app = FastAPI(title="SupportPilot", version="0.1.0")
PROJECT_DIR = Path(__file__).resolve().parents[1]


def load_dotenv() -> None:
    """Cron and a local terminal may not export .env values automatically."""
    env_file = PROJECT_DIR / ".env"
    if not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_database_url() -> str:
    """Use one local password setting, while still supporting a deployment URL."""
    if database_url := os.environ.get("DATABASE_URL"):
        return database_url

    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        raise RuntimeError("Set DATABASE_URL or POSTGRES_PASSWORD in .env or the environment.")

    user = quote(os.environ.get("POSTGRES_USER", "supportpilot"), safe="")
    password = quote(password, safe="")
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    database = quote(os.environ.get("POSTGRES_DB", "supportpilot"), safe="")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


def read_rows(sql: str, parameters: tuple[object, ...] = ()) -> list[dict[str, object]]:
    """Keep database handling in one place so each endpoint stays easy to read."""
    try:
        with psycopg.connect(get_database_url(), row_factory=dict_row) as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, parameters)
                return list(cursor.fetchall())
    except (psycopg.Error, RuntimeError) as error:
        raise HTTPException(status_code=503, detail="Database is unavailable.") from error


load_dotenv()


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/health")
def health() -> dict[str, str]:
    read_rows(queries.HEALTH_CHECK)
    return {"status": "ok"}


@app.get("/errors/top")
def top_errors(limit: int = Query(default=10, ge=1, le=100)) -> list[dict[str, object]]:
    return read_rows(queries.TOP_ERROR_GROUPS, (limit,))


@app.get("/errors/trend")
def error_trend(hours: int = Query(default=24, ge=1, le=168)) -> list[dict[str, object]]:
    return read_rows(queries.ERROR_TREND, (hours,))


@app.get("/queries/slow")
def slow_queries(limit: int = Query(default=20, ge=1, le=100)) -> list[dict[str, object]]:
    return read_rows(queries.SLOW_QUERIES, (limit,))


@app.get("/metrics/latest")
def latest_metrics() -> dict[str, object] | None:
    rows = read_rows(queries.LATEST_METRICS)
    return rows[0] if rows else None


@app.post("/errors/{group_id}/analyze")
def analyze_error(group_id: int = ApiPath(ge=1)) -> dict[str, object]:
    rows = read_rows(queries.ERROR_GROUP_BY_ID, (group_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Error group not found.")
    try:
        return rca.analyze_error_group(rows[0])
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
