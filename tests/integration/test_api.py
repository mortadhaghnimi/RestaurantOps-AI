import os

import pytest
from fastapi.testclient import TestClient

# Defaults aligned with CI; fixture also sets these and clears settings cache.
os.environ.setdefault("DATABASE_URL", "sqlite:///./data/test_restaurantops.db")
os.environ.setdefault("SYNTHETIC_DEMO", "false")
os.environ.setdefault("APP_ENV", "development")

TEST_API_KEY = "ci-test-api-key"
TEST_JWT_SECRET = "ci-test-jwt-secret"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("SYNTHETIC_DEMO", "false")
    monkeypatch.setenv("APP_ENV", "development")
    # Non-default API key disables the local-dev unauthenticated bypass in require_auth.
    monkeypatch.setenv("API_KEY", os.environ.get("API_KEY", TEST_API_KEY))
    monkeypatch.setenv("JWT_SECRET", os.environ.get("JWT_SECRET", TEST_JWT_SECRET))

    import restaurantops.config.settings as settings_mod
    import restaurantops.db.session as session_mod

    session_mod._engine = None
    session_mod._SessionLocal = None
    settings_mod.get_settings.cache_clear()

    from restaurantops.api.main import create_app
    from restaurantops.db.session import init_db

    init_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def _api_key() -> str:
    return os.environ.get("API_KEY", TEST_API_KEY)


def test_root_and_health(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "version" in r.json()
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    body = h.json()
    assert body["database"] == "ok"


def test_login_and_occupancy(client):
    bad = client.post("/api/v1/auth/login", json={"username": "x", "password": "y"})
    assert bad.status_code == 401
    ok = client.post(
        "/api/v1/auth/login",
        json={"username": "manager", "password": "changeme"},
    )
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    occ = client.get(
        "/api/v1/occupancy/live",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert occ.status_code == 200
    data = occ.json()
    assert "tables" in data
    assert data["data_freshness"] in {"unavailable", "simulated", "live", "stale"}


def test_tables_layout_rejects_unauthenticated(client):
    r = client.get("/api/v1/tables/layout")
    assert r.status_code == 401


def test_tables_layout(client):
    # Authenticate with the configured API key (same pattern as edge ingest / CI).
    r = client.get(
        "/api/v1/tables/layout",
        headers={"X-API-Key": _api_key()},
    )
    assert r.status_code == 200
    body = r.json()
    zones = body.get("zones") or body.get("tables")
    assert len(zones) >= 5
    # Dining tables only — entrance excluded from occupancy denominator
    dining = [z for z in zones if z.get("zone_type", "table") == "table"]
    assert len(dining) == 5
    assert all(z.get("counts_for_occupancy", True) for z in dining)


def test_tables_layout_accepts_bearer_token(client):
    ok = client.post(
        "/api/v1/auth/login",
        json={"username": "manager", "password": "changeme"},
    )
    assert ok.status_code == 200
    token = ok.json()["access_token"]
    r = client.get(
        "/api/v1/tables/layout",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    assert "zones" in r.json() or "tables" in r.json()
