from fastapi.testclient import TestClient

from api import main, queries


def make_client(monkeypatch):
    calls: list[tuple[str, tuple[object, ...]]] = []

    def fake_read_rows(sql: str, parameters: tuple[object, ...] = ()):  # type: ignore[no-untyped-def]
        calls.append((sql, parameters))
        if sql == queries.HEALTH_CHECK:
            return [{"ok": 1}]
        if sql == queries.TOP_ERROR_GROUPS:
            return [{"id": 7, "category": "deadlock", "signature": "deadlock detected", "count": 3}]
        if sql == queries.ERROR_TREND:
            return [{"hour": "2026-12-14T17:00:00+00:00", "category": "deadlock", "count": 2}]
        if sql == queries.SLOW_QUERIES:
            return [{"ts": "2026-12-14T17:00:00+00:00", "level": "LOG", "message": "duration: 900 ms"}]
        if sql == queries.LATEST_METRICS:
            return [{"ts": "2026-12-14T17:00:00+00:00", "disk_used_pct": 42, "mem_used_pct": 55, "connections": 4}]
        if sql == queries.ERROR_GROUP_BY_ID:
            return [{"id": 7, "category": "deadlock", "signature": "deadlock detected", "count": 3}]
        raise AssertionError(f"Unexpected SQL: {sql}")

    monkeypatch.setattr(main, "read_rows", fake_read_rows)
    return TestClient(main.app), calls


def test_health_uses_database_check(monkeypatch) -> None:
    client, calls = make_client(monkeypatch)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert calls == [(queries.HEALTH_CHECK, ())]


def test_error_endpoints_return_dashboard_data(monkeypatch) -> None:
    client, calls = make_client(monkeypatch)

    top = client.get("/errors/top?limit=3")
    trend = client.get("/errors/trend?hours=12")
    slow = client.get("/queries/slow?limit=4")

    assert top.json()[0]["category"] == "deadlock"
    assert trend.json()[0]["count"] == 2
    assert slow.json()[0]["level"] == "LOG"
    assert calls == [
        (queries.TOP_ERROR_GROUPS, (3,)),
        (queries.ERROR_TREND, (12,)),
        (queries.SLOW_QUERIES, (4,)),
    ]


def test_metrics_and_dashboard_page(monkeypatch) -> None:
    client, calls = make_client(monkeypatch)

    metrics = client.get("/metrics/latest")
    page = client.get("/")

    assert metrics.json()["connections"] == 4
    assert "new Chart" in page.text
    assert calls == [(queries.LATEST_METRICS, ())]


def test_analyze_endpoint_uses_runbook_analysis(monkeypatch) -> None:
    client, calls = make_client(monkeypatch)
    monkeypatch.setattr(
        main.rca,
        "analyze_error_group",
        lambda group: {"root_cause": group["signature"], "suggested_fix": "retry", "sources": ["deadlock.md"]},
    )

    response = client.post("/errors/7/analyze")

    assert response.status_code == 200
    assert response.json()["sources"] == ["deadlock.md"]
    assert calls == [(queries.ERROR_GROUP_BY_ID, (7,))]
