"""Application settings loaded from environment and YAML configs."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "RestaurantOps"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    api_key: str = "dev-api-key-change-me"
    jwt_secret: str = "dev-jwt-secret-change-me"
    access_token_expire_minutes: int = 480
    manager_username: str = "manager"
    manager_password: str = "changeme"
    # When false, /auth/login is disabled (API-key-only). Recommended for cloud ingest API.
    manager_auth_enabled: bool = True

    database_url: str = "sqlite:///./data/restaurantops.db"

    inference_device: Literal["auto", "cpu", "cuda"] = "auto"
    model_name: str = "yolov8n.pt"
    model_path: str = "data/models/yolov8n.pt"
    inference_imgsz: int = 416
    inference_conf: float = 0.30
    frame_stride: int = 1
    max_vram_fraction: float = 0.7

    track_id_ttl_seconds: int = 3600
    event_retention_days: int = 90
    store_raw_video: bool = False
    enable_face_blur: bool = False

    prometheus_enabled: bool = True
    metrics_port: int = 9090

    mlflow_tracking_uri: str = "http://localhost:5000"
    mlflow_experiment_name: str = "restaurantops-cv"

    synthetic_demo: bool = False
    demo_fps: int = 10
    # Auto-start source on API boot: webcam | synthetic | none
    default_video_source: str = "webcam"

    config_path: str = "configs/default.yaml"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


def load_yaml_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path or Settings().config_path)
    if not cfg_path.is_absolute():
        cfg_path = ROOT / cfg_path
    with cfg_path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_tables_config(path: str | Path | None = None) -> dict[str, Any]:
    if path is None:
        cfg = load_yaml_config()
        path = cfg.get("tables", {}).get("config_path", "configs/tables_demo.yaml")
    tables_path = Path(path)
    if not tables_path.is_absolute():
        tables_path = ROOT / tables_path
    with tables_path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


@lru_cache
def get_settings() -> Settings:
    return Settings()


def project_root() -> Path:
    return ROOT
