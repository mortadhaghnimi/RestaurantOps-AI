"""In-process pipeline runtime shared by API routes."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from restaurantops.config import load_yaml_config
from restaurantops.db.models import (
    AlertRow,
    OccupancySnapshot,
    OperationalEventRow,
    SystemHealthRow,
)
from restaurantops.db.session import session_factory
from restaurantops.events.processor import FrameInsight

# InferencePipeline imported lazily in start() so cloud/K8s slim images
# can serve ingest/analytics without torch/ultralytics.

logger = logging.getLogger(__name__)


class PipelineRuntime:
    def __init__(self) -> None:
        self.pipeline: Any | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.latest: FrameInsight | None = None
        self.latest_jpeg: bytes | None = None
        self.recent_events: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self._snapshot_every = 2.0
        self._last_snapshot = 0.0
        self._last_health_write = 0.0
        self.source_kind: str = "webcam"
        self._seen_event_ids: set[str] = set()
        self._seen_event_order: list[str] = []

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(
        self,
        max_frames: int | None = None,
        source: str | None = None,
    ) -> None:
        if self.running:
            return
        self._stop.clear()
        cfg = load_yaml_config()
        if source:
            cfg.setdefault("video", {})["source"] = source
            self.source_kind = source
        else:
            self.source_kind = str(cfg.get("video", {}).get("source", "synthetic"))

        from restaurantops.cv.pipeline import InferencePipeline

        use_gt = self.source_kind == "synthetic"
        self.pipeline = InferencePipeline(
            config=cfg,
            use_synthetic_detections=use_gt,
            on_insight=self._on_insight,
        )
        self.pipeline.setup()

        def _run() -> None:
            assert self.pipeline is not None
            try:
                for insight in self.pipeline.run(max_frames=max_frames):
                    _ = insight
                    # Keep a copy of the latest annotated JPEG for streaming.
                    with self.lock:
                        if self.pipeline and self.pipeline.latest_jpeg:
                            self.latest_jpeg = self.pipeline.latest_jpeg
                    if self._stop.is_set():
                        break
            except Exception:  # noqa: BLE001
                logger.exception("Pipeline runtime crashed")
            finally:
                if self.pipeline:
                    self.pipeline.stop()

        self._thread = threading.Thread(target=_run, name="cv-pipeline", daemon=True)
        self._thread.start()
        logger.info("Pipeline runtime started source=%s", self.source_kind)

    def stop(self) -> None:
        self._stop.set()
        if self.pipeline:
            self.pipeline.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)
        self._thread = None

    def restart(self, source: str) -> None:
        self.stop()
        time.sleep(0.3)
        self.start(source=source)

    def get_jpeg(self) -> bytes | None:
        with self.lock:
            if self.pipeline and self.pipeline.latest_jpeg:
                self.latest_jpeg = self.pipeline.latest_jpeg
            return self.latest_jpeg

    def _dedupe_events(self, events: list) -> list:
        """Drop duplicate event IDs within a rolling window."""
        unique = []
        for ev in events:
            eid = ev.event_id or ev.fingerprint()
            if eid in self._seen_event_ids:
                continue
            self._seen_event_ids.add(eid)
            self._seen_event_order.append(eid)
            unique.append(ev)
        # Cap memory
        while len(self._seen_event_order) > 2000:
            old = self._seen_event_order.pop(0)
            self._seen_event_ids.discard(old)
        return unique

    def _on_insight(self, insight: FrameInsight) -> None:
        new_events = self._dedupe_events(insight.events)
        with self.lock:
            self.latest = insight
            if self.pipeline and self.pipeline.latest_jpeg:
                self.latest_jpeg = self.pipeline.latest_jpeg
            for ev in new_events:
                self.recent_events.append(ev.to_dict())
            self.recent_events = self.recent_events[-200:]

        # Prometheus gauges (best-effort)
        try:
            from restaurantops.metrics.prometheus_metrics import (
                CAMERA_FPS,
                E2E_LATENCY,
                INFERENCE_LATENCY,
                OCCUPANCY_PCT,
                PIPELINE_FPS,
            )

            m = self.pipeline.metrics.summary() if self.pipeline else {}
            if m.get("processed_fps") is not None:
                PIPELINE_FPS.set(float(m["processed_fps"]))
            if m.get("camera_fps") is not None:
                CAMERA_FPS.set(float(m["camera_fps"]))
            if m.get("inference_ms_avg") is not None:
                INFERENCE_LATENCY.observe(float(m["inference_ms_avg"]))
            if m.get("e2e_ms_avg") is not None:
                E2E_LATENCY.observe(float(m["e2e_ms_avg"]))
            OCCUPANCY_PCT.set(float(insight.occupancy_pct))
        except Exception:  # noqa: BLE001
            pass

        now = time.time()
        try:
            Session = session_factory()
            with Session() as db:
                for ev in new_events:
                    db.add(
                        OperationalEventRow(
                            event_type=ev.event_type,
                            timestamp=ev.timestamp,
                            table_id=ev.table_id,
                            evidence=ev.evidence.value,
                            mode=ev.mode,
                            payload=ev.payload,
                        )
                    )
                    if ev.event_type == "cleaning_candidate":
                        db.add(
                            AlertRow(
                                alert_type="cleaning_candidate",
                                severity="info",
                                message=(
                                    f"{ev.payload.get('label', ev.table_id)} may need attention "
                                    f"(inferred after vacancy)."
                                ),
                                table_id=ev.table_id,
                                evidence="inferred",
                                timestamp=ev.timestamp,
                            )
                        )
                    if ev.event_type == "table_occupied" and insight.occupancy_pct >= 85:
                        db.add(
                            AlertRow(
                                alert_type="high_occupancy",
                                severity="warning",
                                message=f"Occupancy at {insight.occupancy_pct:.0f}%",
                                table_id=None,
                                evidence="observed",
                                timestamp=ev.timestamp,
                            )
                        )

                if now - self._last_snapshot >= self._snapshot_every:
                    db.add(
                        OccupancySnapshot(
                            timestamp=insight.timestamp,
                            person_count=insight.person_count,
                            occupied_tables=insight.occupied_tables,
                            vacant_tables=insight.vacant_tables,
                            cleaning_candidates=insight.cleaning_candidates,
                            occupancy_pct=insight.occupancy_pct,
                            mode=insight.mode,
                            tables_json={"tables": [t.to_dict() for t in insight.tables]},
                        )
                    )
                    self._last_snapshot = now

                if self.pipeline and now - self._last_health_write >= 5.0:
                    m = self.pipeline.metrics.summary()
                    db.add(
                        SystemHealthRow(
                            timestamp=now,
                            fps=m.get("fps"),
                            inference_ms_avg=m.get("inference_ms_avg"),
                            inference_ms_p95=m.get("inference_ms_p95"),
                            source_status=insight.mode,
                            details=m,
                        )
                    )
                    self._last_health_write = now
                db.commit()
        except Exception:  # noqa: BLE001
            logger.exception("Failed to persist insight")

    def ingest_cloud_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Accept edge-forwarded events + optional occupancy snapshot (no raw video)."""
        from restaurantops.events.processor import FrameInsight
        from restaurantops.events.types import EvidenceLevel, TableOccupancyState, TableStatus

        events_in = payload.get("events") or []
        occ = payload.get("occupancy")
        accepted = 0
        skipped = 0

        # Apply occupancy to live dashboard state
        if isinstance(occ, dict) and occ.get("tables") is not None:
            tables = []
            for t in occ.get("tables") or []:
                try:
                    status = TableStatus(t.get("status", "unknown"))
                except ValueError:
                    status = TableStatus.UNKNOWN
                try:
                    evidence = EvidenceLevel(t.get("evidence", "observed"))
                except ValueError:
                    evidence = EvidenceLevel.OBSERVED
                tables.append(
                    TableOccupancyState(
                        table_id=str(t.get("table_id")),
                        label=str(t.get("label", t.get("table_id"))),
                        capacity=int(t.get("capacity", 2)),
                        status=status,
                        occupant_count=int(t.get("occupant_count", 0)),
                        track_ids=list(t.get("track_ids") or []),
                        occupied_since=t.get("occupied_since"),
                        vacant_since=t.get("vacant_since"),
                        last_turnover_seconds=t.get("last_turnover_seconds"),
                        evidence=evidence,
                        notes=str(t.get("notes") or "edge-ingested"),
                        zone_type=str(t.get("zone_type", "table")),
                        counts_for_occupancy=bool(t.get("counts_for_occupancy", True)),
                    )
                )
            insight = FrameInsight(
                timestamp=float(occ.get("timestamp") or time.time()),
                frame_id=int(time.time()),
                person_count=int(occ.get("person_count", 0)),
                tables=tables,
                events=[],
                occupied_tables=int(occ.get("occupied_tables", 0)),
                vacant_tables=int(occ.get("vacant_tables", 0)),
                cleaning_candidates=int(occ.get("cleaning_candidates", 0)),
                occupancy_pct=float(occ.get("occupancy_pct", 0.0)),
                table_count=int(occ.get("table_count", len([x for x in tables if x.counts_for_occupancy]))),
                mode=str(occ.get("mode", "live")),
            )
            with self.lock:
                self.latest = insight
                self.source_kind = "edge-cloud"

        # Persist deduped events
        Session = session_factory()
        with Session() as db:
            for ev in events_in:
                eid = str(ev.get("event_id") or "")
                if eid and eid in self._seen_event_ids:
                    skipped += 1
                    continue
                if eid:
                    self._seen_event_ids.add(eid)
                    self._seen_event_order.append(eid)
                    while len(self._seen_event_order) > 2000:
                        old = self._seen_event_order.pop(0)
                        self._seen_event_ids.discard(old)
                db.add(
                    OperationalEventRow(
                        event_type=str(ev.get("event_type")),
                        timestamp=float(ev.get("timestamp") or time.time()),
                        table_id=ev.get("table_id"),
                        evidence=str(ev.get("evidence", "observed")),
                        mode=str(ev.get("mode", "live")),
                        payload=ev.get("payload") or {},
                    )
                )
                with self.lock:
                    self.recent_events.append(ev)
                    self.recent_events = self.recent_events[-200:]
                accepted += 1
            if isinstance(occ, dict):
                db.add(
                    OccupancySnapshot(
                        timestamp=float(occ.get("timestamp") or time.time()),
                        person_count=int(occ.get("person_count", 0)),
                        occupied_tables=int(occ.get("occupied_tables", 0)),
                        vacant_tables=int(occ.get("vacant_tables", 0)),
                        cleaning_candidates=int(occ.get("cleaning_candidates", 0)),
                        occupancy_pct=float(occ.get("occupancy_pct", 0.0)),
                        mode=str(occ.get("mode", "live")),
                        tables_json={"tables": occ.get("tables") or []},
                    )
                )
            db.commit()
        return {"accepted_events": accepted, "skipped_duplicates": skipped}

    def health(self) -> dict[str, Any]:
        base = (
            self.pipeline.health()
            if self.pipeline
            else {"running": False, "mode": "unknown", "metrics": {}, "source": {}}
        )
        base["source_kind"] = self.source_kind
        base["has_preview"] = self.get_jpeg() is not None
        return base


runtime = PipelineRuntime()
