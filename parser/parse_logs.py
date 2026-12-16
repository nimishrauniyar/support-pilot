"""Parse SupportPilot collector reports and store incident evidence in PostgreSQL."""

from __future__ import annotations

import argparse
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Iterable
from urllib.parse import quote


POSTGRES_LINE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)? "
    r"(?:UTC|[+-]\d{2}(?::?\d{2})?)) \[\d+\] "
    r"(?P<level>[A-Z]+):\s+(?P<message>.*)$"
)
COLLECTION_TIMESTAMP = re.compile(r"^SupportPilot collection: (?P<ts>\S+)$")
PERCENT = re.compile(r"\b(?P<value>\d{1,3})%\b")
MEMORY_LINE = re.compile(r"^Mem:\s+(?P<total>\d+)\s+(?P<used>\d+)")
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
IDENTIFIER = re.compile(r"\b(?P<name>id|pid|process|transaction|session)\s*=\s*\S+", re.I)
NUMBER = re.compile(r"\b\d+(?:\.\d+)?\b")
WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class LogEvent:
    ts: datetime
    level: str
    category: str
    message: str
    raw_line: str

    @property
    def signature(self) -> str:
        return normalize_message(self.message)


@dataclass(frozen=True)
class SystemMetrics:
    ts: datetime
    disk_used_pct: Decimal | None
    mem_used_pct: Decimal | None
    connections: int | None


def load_dotenv(path: Path) -> None:
    """Load simple KEY=value settings without adding another runtime dependency."""
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def parse_timestamp(value: str) -> datetime:
    """PostgreSQL logs use UTC by default; make that explicit for PostgreSQL."""
    return datetime.fromisoformat(value.replace(" UTC", "+00:00"))


def classify(message: str) -> str:
    text = message.lower()
    if "password authentication failed" in text or "authentication failed" in text or "connection refused" in text:
        return "connection_failure"
    if text.startswith("duration:") or "slow query" in text:
        return "slow_query"
    if "deadlock detected" in text:
        return "deadlock"
    if "too many clients" in text or "too many connections" in text or "remaining connection slots" in text:
        return "too_many_connections"
    if "no space left on device" in text or "disk full" in text:
        return "disk_full"
    return "other"


def normalize_message(message: str) -> str:
    """Make repeated errors group together even when their IDs and numbers differ."""
    normalized = UUID.sub("<id>", message.lower())
    normalized = IDENTIFIER.sub(lambda match: f"{match.group('name').lower()}=<id>", normalized)
    normalized = NUMBER.sub("<number>", normalized)
    return WHITESPACE.sub(" ", normalized).strip()


def parse_log_line(raw_line: str) -> LogEvent | None:
    match = POSTGRES_LINE.match(raw_line.rstrip("\n"))
    if not match:
        return None
    message = match.group("message")
    level = match.group("level")
    category = classify(message)
    # Connection audit entries are expected noise; retain incidents and slow queries only.
    if level not in {"ERROR", "FATAL", "PANIC", "WARNING"} and category != "slow_query":
        return None
    return LogEvent(
        ts=parse_timestamp(match.group("ts")),
        level=level,
        category=category,
        message=message,
        raw_line=raw_line.rstrip("\n"),
    )


def parse_log_file(path: Path) -> list[LogEvent]:
    """Ignore collector headings and retain only PostgreSQL lines matched by the regex."""
    return [
        event
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
        if (event := parse_log_line(line)) is not None
    ]


def parse_system_metrics(path: Path) -> SystemMetrics | None:
    """Read the metrics sections written by collector/collect.sh when they are present."""
    timestamp: datetime | None = None
    disk_used_pct: Decimal | None = None
    mem_used_pct: Decimal | None = None
    connections: int | None = None
    section = ""

    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        timestamp_match = COLLECTION_TIMESTAMP.match(line)
        if timestamp_match:
            timestamp = datetime.strptime(timestamp_match.group("ts"), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section == "disk_usage" and disk_used_pct is None:
            percent = PERCENT.search(line)
            if percent:
                disk_used_pct = Decimal(percent.group("value"))
        elif section == "memory_mb" and mem_used_pct is None:
            memory = MEMORY_LINE.match(line)
            if memory and int(memory.group("total")):
                mem_used_pct = (Decimal(memory.group("used")) * 100 / Decimal(memory.group("total"))).quantize(
                    Decimal("0.01")
                )
        elif section == "active_db_connections" and line.isdigit():
            connections = int(line)

    if timestamp is None:
        return None
    return SystemMetrics(timestamp, disk_used_pct, mem_used_pct, connections)


def group_events(events: Iterable[LogEvent]) -> dict[tuple[str, str], tuple[int, datetime, datetime]]:
    groups: dict[tuple[str, str], tuple[int, datetime, datetime]] = {}
    for event in events:
        key = (event.category, event.signature)
        count, first_seen, last_seen = groups.get(key, (0, event.ts, event.ts))
        groups[key] = (count + 1, min(first_seen, event.ts), max(last_seen, event.ts))
    return groups


def save_results(events: list[LogEvent], metrics: list[SystemMetrics], database_url: str) -> None:
    """Store each raw line once, then update summaries only for new evidence."""
    import psycopg

    with psycopg.connect(database_url) as connection:
        with connection.cursor() as cursor:
            inserted_events: list[LogEvent] = []
            for event in events:
                cursor.execute(
                    """
                INSERT INTO log_events (ts, level, category, message, raw_line)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (raw_line) DO NOTHING
                RETURNING id
                """,
                    (event.ts, event.level, event.category, event.message, event.raw_line),
                )
                if cursor.fetchone() is not None:
                    inserted_events.append(event)

            for (category, signature), (count, first_seen, last_seen) in group_events(inserted_events).items():
                cursor.execute(
                    """
                    INSERT INTO error_groups (category, signature, count, first_seen, last_seen)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (category, signature) DO UPDATE SET
                        count = error_groups.count + EXCLUDED.count,
                        first_seen = LEAST(error_groups.first_seen, EXCLUDED.first_seen),
                        last_seen = GREATEST(error_groups.last_seen, EXCLUDED.last_seen)
                    """,
                    (category, signature, count, first_seen, last_seen),
                )

            cursor.executemany(
                """
                INSERT INTO system_metrics (ts, disk_used_pct, mem_used_pct, connections)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (ts) DO UPDATE SET
                    disk_used_pct = EXCLUDED.disk_used_pct,
                    mem_used_pct = EXCLUDED.mem_used_pct,
                    connections = EXCLUDED.connections
                """,
                [(metric.ts, metric.disk_used_pct, metric.mem_used_pct, metric.connections) for metric in metrics],
            )


def collected_files(arguments: list[str], data_dir: Path) -> list[Path]:
    paths = [Path(argument) for argument in arguments] if arguments else sorted(data_dir.glob("collection-*.log"))
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"Collected log file not found: {path}")
    return paths


def get_database_url() -> str:
    """Allow a full deployment URL, while keeping the local .env easy to explain."""
    if database_url := os.environ.get("DATABASE_URL"):
        return database_url

    password = os.environ.get("POSTGRES_PASSWORD")
    if not password:
        raise SystemExit("Set DATABASE_URL or POSTGRES_PASSWORD in .env or the environment.")

    user = quote(os.environ.get("POSTGRES_USER", "supportpilot"), safe="")
    password = quote(password, safe="")
    host = os.environ.get("POSTGRES_HOST", "127.0.0.1")
    port = os.environ.get("POSTGRES_PORT", "5432")
    database = quote(os.environ.get("POSTGRES_DB", "supportpilot"), safe="")
    return f"postgresql://{user}:{password}@{host}:{port}/{database}"


def main() -> None:
    project_dir = Path(__file__).resolve().parents[1]
    load_dotenv(project_dir / ".env")

    argument_parser = argparse.ArgumentParser(description="Parse SupportPilot collector reports into PostgreSQL.")
    argument_parser.add_argument("files", nargs="*", help="Collector reports to parse; defaults to data/collection-*.log")
    args = argument_parser.parse_args()

    data_dir = Path(os.environ.get("COLLECTOR_DATA_DIR", project_dir / "data"))
    if not data_dir.is_absolute():
        data_dir = project_dir / data_dir
    files = collected_files(args.files, data_dir)
    if not files:
        # A fresh Compose stack has no reports yet; this is not an ingestion failure.
        print("No collector reports found; nothing to parse.")
        return

    events = [event for path in files for event in parse_log_file(path)]
    metrics = [metric for path in files if (metric := parse_system_metrics(path)) is not None]
    save_results(events, metrics, get_database_url())
    print(f"Stored {len(events)} log events and {len(metrics)} system metric snapshots.")


if __name__ == "__main__":
    main()
