"""Authenticated cloud ingest + dedupe persistence smoke."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("SYNTHETIC_DEMO", "false")
os.environ.setdefault("APP_ENV", "development")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "ingest.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("SYNTHETIC_DEMO", "false")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("API_KEY", "test-ingest-key-ok!")
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-value-32chars-min!!")
    monkeypatch.setenv("MANAGER_AUTH_ENABLED", "false")

    import restaurantops.config as config_mod
    import restaurantops.db.session as session_mod

    session_mod._engine = None
    session_mod._SessionLocal = None
    if hasattr(config_mod, "get_settings"):
        config_mod.get_settings.cache_clear()

    from restaurantops.api.main import create_app
    from restaurantops.db.session import init_db

    init_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def test_ingest_requires_auth(client: TestClient) -> None:
    r = client.post("/api/v1/ingest/events", json={"events": [], "occupancy": None})
    assert r.status_code in (401, 403)


def test_ingest_with_api_key(client: TestClient) -> None:
    payload = {
        "events": [
            {
                "event_id": "evt-100",
                "event_type": "table_occupied",
                "timestamp": 1_700_000_000.0,
                "table_id": "T1",
            }
        ],
        "occupancy": {
            "occupied_tables": 1,
            "table_count": 5,
            "occupancy_pct": 20.0,
            "timestamp": 1_700_000_000.0,
            "tables": [
                {
                    "table_id": "T1",
                    "label": "T1",
                    "capacity": 2,
                    "status": "occupied",
                    "occupant_count": 1,
                    "counts_for_occupancy": True,
                }
            ],
        },
    }
    r = client.post(
        "/api/v1/ingest/events",
        headers={"X-API-Key": "test-ingest-key-ok!"},
        json=payload,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
