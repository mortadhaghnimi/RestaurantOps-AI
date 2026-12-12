"""Pydantic schemas for the manager API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    username: str
    password: str


class TableStateOut(BaseModel):
    table_id: str
    label: str
    capacity: int
    status: str
    occupant_count: int
    track_ids: list[int] = []
    occupied_since: float | None = None
    vacant_since: float | None = None
    last_turnover_seconds: float | None = None
    evidence: str
    notes: str = ""
    zone_type: str = "table"
    counts_for_occupancy: bool = True


class LiveOccupancyOut(BaseModel):
    mode: Literal["live", "simulated", "historical"]
    timestamp: float | None
    person_count: int
    occupied_tables: int
    vacant_tables: int
    cleaning_candidates: int
    occupancy_pct: float
    table_count: int = 0
    tables: list[TableStateOut]
    data_freshness: str = Field(
        description="live | simulated | stale | unavailable",
    )


class EventOut(BaseModel):
    id: int | None = None
    event_type: str
    timestamp: float
    table_id: str | None
    evidence: str
    mode: str
    payload: dict[str, Any] = {}


class AlertOut(BaseModel):
    id: int
    alert_type: str
    severity: str
    message: str
    table_id: str | None
    evidence: str
    acknowledged: bool
    timestamp: float


class HealthOut(BaseModel):
    status: str
    mode: str
    api: str = "ok"
    pipeline: dict[str, Any]
    database: str
    metrics: dict[str, Any] = {}


class HourlyOccupancyOut(BaseModel):
    hour: int
    avg_occupancy_pct: float
    samples: int


class TurnoverStatsOut(BaseModel):
    table_id: str
    label: str
    turnovers: int
    avg_dwell_seconds: float | None
    last_dwell_seconds: float | None


class PipelineControlOut(BaseModel):
    running: bool
    mode: str
    message: str
