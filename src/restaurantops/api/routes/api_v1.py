"""REST API v1 for the manager dashboard."""

from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from restaurantops.api.auth import (
    create_access_token,
    manager_login_allowed,
    require_auth,
    verify_password,
)
from restaurantops.api.runtime import runtime
from restaurantops.api.schemas import (
    AlertOut,
    EventOut,
    HealthOut,
    HourlyOccupancyOut,
    LiveOccupancyOut,
    LoginRequest,
    PipelineControlOut,
    TableStateOut,
    TokenResponse,
    TurnoverStatsOut,
)
from restaurantops.config import load_tables_config
from restaurantops.db.models import AlertRow, OccupancySnapshot, OperationalEventRow
from restaurantops.db.session import get_db

router = APIRouter(prefix="/api/v1")


class PipelineStartRequest(BaseModel):
    source: str = Field(
        default="synthetic",
        description="synthetic | webcam | file — webcam uses the PC camera (not the browser)",
    )


class IngestRequest(BaseModel):
    sent_at: float | None = None
    events: list[dict[str, Any]] = Field(default_factory=list)
    occupancy: dict[str, Any] | None = None



@router.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest) -> TokenResponse:
    if not manager_login_allowed():
        raise HTTPException(
            status_code=403,
            detail="Manager password login is disabled for this deployment",
        )
    if not verify_password(body.password, body.username):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return TokenResponse(access_token=create_access_token(body.username))


@router.get("/health", response_model=HealthOut)
def health(db: Annotated[Session, Depends(get_db)]) -> HealthOut:
    try:
        db.execute(select(OccupancySnapshot.id).limit(1))
        db_status = "ok"
    except Exception as exc:  # noqa: BLE001
        db_status = f"error:{exc}"
    pipe = runtime.health()
    status = "ok" if runtime.running or pipe.get("mode") else "degraded"
    return HealthOut(
        status=status,
        mode=str(pipe.get("mode", "unknown")),
        pipeline=pipe,
        database=db_status,
        metrics=pipe.get("metrics", {}),
    )


@router.post("/pipeline/start", response_model=PipelineControlOut)
def start_pipeline(
    _: Annotated[dict, Depends(require_auth)] = None,
    body: PipelineStartRequest | None = None,
) -> PipelineControlOut:
    source = (body.source if body else "synthetic").lower()
    if source not in {"synthetic", "webcam", "file"}:
        raise HTTPException(status_code=400, detail="source must be synthetic|webcam|file")
    if runtime.running:
        runtime.restart(source)
    else:
        runtime.start(source=source)
    return PipelineControlOut(
        running=runtime.running,
        mode=runtime.health().get("mode", "unknown"),
        message=f"Pipeline started with source={source}",
    )


@router.post("/pipeline/stop", response_model=PipelineControlOut)
def stop_pipeline(_: Annotated[dict, Depends(require_auth)] = None) -> PipelineControlOut:
    runtime.stop()
    return PipelineControlOut(running=False, mode="stopped", message="Pipeline stopped")


def _mjpeg_frames() -> Iterator[bytes]:
    """Yield multipart MJPEG frames from the latest annotated preview."""
    while True:
        jpeg = runtime.get_jpeg()
        if jpeg:
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n"
            )
        time.sleep(0.08)


@router.get("/stream/annotated")
def stream_annotated(_: Annotated[dict, Depends(require_auth)] = None) -> StreamingResponse:
    """Live annotated video (MJPEG) with track boxes and table ROIs."""
    return StreamingResponse(
        _mjpeg_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache"},
    )


@router.get("/stream/snapshot.jpg")
def stream_snapshot(_: Annotated[dict, Depends(require_auth)] = None) -> Response:
    jpeg = runtime.get_jpeg()
    if not jpeg:
        raise HTTPException(status_code=503, detail="No preview frame yet — start the pipeline")
    return Response(content=jpeg, media_type="image/jpeg")


@router.post("/ingest/events")
def ingest_events(
    body: IngestRequest,
    _: Annotated[dict, Depends(require_auth)] = None,
) -> dict[str, Any]:
    """Edge→cloud ingestion: anonymous events + aggregate occupancy only (no video)."""
    result = runtime.ingest_cloud_payload(body.model_dump())
    return {"status": "ok", **result}


def _layout_zones(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize zones from zones/tables/ROI keys for the dashboard."""
    zones: list[dict[str, Any]] = []
    seen: set[str] = set()
    for key, default_type in (("zones", None), ("tables", "table"), ("regions_of_interest", "entrance")):
        for raw in cfg.get(key, []) or []:
            zid = str(raw["id"])
            if zid in seen:
                continue
            seen.add(zid)
            ztype = raw.get("zone_type") or raw.get("type") or default_type or "table"
            if ztype == "zone":
                ztype = "entrance"
            counts = raw.get(
                "counts_for_occupancy",
                ztype == "table",
            )
            zones.append(
                {
                    "id": zid,
                    "label": raw.get("label", zid),
                    "capacity": int(raw.get("capacity", 2 if ztype == "table" else 0)),
                    "polygon": raw["polygon"],
                    "zone_type": ztype,
                    "counts_for_occupancy": bool(counts) if ztype == "table" else bool(raw.get("counts_for_occupancy", False)),
                }
            )
    return zones


@router.get("/occupancy/live", response_model=LiveOccupancyOut)
def live_occupancy(_: Annotated[dict, Depends(require_auth)] = None) -> LiveOccupancyOut:
    insight = runtime.latest
    if insight is None:
        tables_cfg = load_tables_config()
        zones = _layout_zones(tables_cfg)
        tables = [
            TableStateOut(
                table_id=z["id"],
                label=z["label"],
                capacity=int(z["capacity"]),
                status="unknown",
                occupant_count=0,
                evidence="observed",
                notes="No live insight yet",
                zone_type=z["zone_type"],
                counts_for_occupancy=z["counts_for_occupancy"],
            )
            for z in zones
        ]
        countable = [t for t in tables if t.counts_for_occupancy]
        return LiveOccupancyOut(
            mode="simulated",
            timestamp=None,
            person_count=0,
            occupied_tables=0,
            vacant_tables=len(countable),
            cleaning_candidates=0,
            occupancy_pct=0.0,
            table_count=len(countable),
            tables=tables,
            data_freshness="unavailable",
        )

    freshness = "simulated" if insight.mode == "simulated" else "live"
    if time.time() - insight.timestamp > 15:
        freshness = "stale"

    return LiveOccupancyOut(
        mode=insight.mode,  # type: ignore[arg-type]
        timestamp=insight.timestamp,
        person_count=insight.person_count,
        occupied_tables=insight.occupied_tables,
        vacant_tables=insight.vacant_tables,
        cleaning_candidates=insight.cleaning_candidates,
        occupancy_pct=insight.occupancy_pct,
        table_count=insight.table_count,
        tables=[TableStateOut(**t.to_dict()) for t in insight.tables],
        data_freshness=freshness,
    )


@router.get("/tables/layout")
def tables_layout(_: Annotated[dict, Depends(require_auth)] = None) -> dict[str, Any]:
    cfg = load_tables_config()
    zones = _layout_zones(cfg)
    return {
        "floor_plan": cfg.get("floor_plan", {}),
        "zones": zones,
        # Backward compatible: tables = dining tables only for older clients
        "tables": [z for z in zones if z.get("zone_type") == "table"],
        "regions_of_interest": [z for z in zones if z.get("zone_type") != "table"],
    }


@router.get("/events", response_model=list[EventOut])
def list_events(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[dict, Depends(require_auth)] = None,
    limit: int = 100,
) -> list[EventOut]:
    rows = db.scalars(
        select(OperationalEventRow).order_by(desc(OperationalEventRow.timestamp)).limit(limit)
    ).all()
    return [
        EventOut(
            id=r.id,
            event_type=r.event_type,
            timestamp=r.timestamp,
            table_id=r.table_id,
            evidence=r.evidence,
            mode=r.mode,
            payload=r.payload or {},
        )
        for r in rows
    ]


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[dict, Depends(require_auth)] = None,
    limit: int = 50,
) -> list[AlertOut]:
    rows = db.scalars(select(AlertRow).order_by(desc(AlertRow.timestamp)).limit(limit)).all()
    return [
        AlertOut(
            id=r.id,
            alert_type=r.alert_type,
            severity=r.severity,
            message=r.message,
            table_id=r.table_id,
            evidence=r.evidence,
            acknowledged=bool(r.acknowledged),
            timestamp=r.timestamp,
        )
        for r in rows
    ]


@router.post("/alerts/{alert_id}/ack", response_model=AlertOut)
def ack_alert(
    alert_id: int,
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[dict, Depends(require_auth)] = None,
) -> AlertOut:
    row = db.get(AlertRow, alert_id)
    if not row:
        raise HTTPException(status_code=404, detail="Alert not found")
    row.acknowledged = 1
    db.commit()
    db.refresh(row)
    return AlertOut(
        id=row.id,
        alert_type=row.alert_type,
        severity=row.severity,
        message=row.message,
        table_id=row.table_id,
        evidence=row.evidence,
        acknowledged=True,
        timestamp=row.timestamp,
    )


@router.get("/analytics/hourly", response_model=list[HourlyOccupancyOut])
def hourly_occupancy(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[dict, Depends(require_auth)] = None,
) -> list[HourlyOccupancyOut]:
    rows = db.scalars(select(OccupancySnapshot).order_by(desc(OccupancySnapshot.timestamp)).limit(5000)).all()
    buckets: dict[int, list[float]] = defaultdict(list)
    for r in rows:
        hour = time.localtime(r.timestamp).tm_hour
        buckets[hour].append(r.occupancy_pct)
    out = []
    for hour in range(24):
        vals = buckets.get(hour, [])
        out.append(
            HourlyOccupancyOut(
                hour=hour,
                avg_occupancy_pct=float(sum(vals) / len(vals)) if vals else 0.0,
                samples=len(vals),
            )
        )
    return out


@router.get("/analytics/turnover", response_model=list[TurnoverStatsOut])
def turnover_stats(
    db: Annotated[Session, Depends(get_db)],
    _: Annotated[dict, Depends(require_auth)] = None,
) -> list[TurnoverStatsOut]:
    rows = db.scalars(
        select(OperationalEventRow).where(OperationalEventRow.event_type == "table_turnover")
    ).all()
    by_table: dict[str, list[float]] = defaultdict(list)
    labels: dict[str, str] = {}
    for r in rows:
        if not r.table_id:
            continue
        dwell = float((r.payload or {}).get("dwell_seconds") or 0)
        by_table[r.table_id].append(dwell)
        labels[r.table_id] = str((r.payload or {}).get("label") or r.table_id)

    # Include tables with zero turnovers from layout
    layout = load_tables_config()
    result: list[TurnoverStatsOut] = []
    seen = set()
    for t in layout.get("tables", []):
        tid = t["id"]
        seen.add(tid)
        vals = by_table.get(tid, [])
        result.append(
            TurnoverStatsOut(
                table_id=tid,
                label=t.get("label", tid),
                turnovers=len(vals),
                avg_dwell_seconds=(sum(vals) / len(vals)) if vals else None,
                last_dwell_seconds=vals[-1] if vals else None,
            )
        )
    for tid, vals in by_table.items():
        if tid in seen:
            continue
        result.append(
            TurnoverStatsOut(
                table_id=tid,
                label=labels.get(tid, tid),
                turnovers=len(vals),
                avg_dwell_seconds=(sum(vals) / len(vals)) if vals else None,
                last_dwell_seconds=vals[-1] if vals else None,
            )
        )
    return result


@router.get("/metrics/inference")
def inference_metrics(_: Annotated[dict, Depends(require_auth)] = None) -> dict[str, Any]:
    return runtime.health().get("metrics", {})
