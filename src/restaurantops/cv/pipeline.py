"""End-to-end inference pipeline: video → detect/track → table events."""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from restaurantops.config import get_settings, load_tables_config, load_yaml_config
from restaurantops.cv.annotate import annotate_frame, encode_jpeg
from restaurantops.cv.detector import PersonDetector
from restaurantops.cv.rois import load_table_rois
from restaurantops.cv.tracker import AnonymousTracker
from restaurantops.cv.video_source import FramePacket, VideoSource, create_video_source
from restaurantops.events.processor import EventProcessor, FrameInsight

logger = logging.getLogger(__name__)


@dataclass
class PipelineMetrics:
    frames_processed: int = 0
    frames_skipped: int = 0
    frames_from_camera: int = 0
    inference_ms: deque[float] = field(default_factory=lambda: deque(maxlen=500))
    end_to_end_ms: deque[float] = field(default_factory=lambda: deque(maxlen=500))
    processed_fps: float = 0.0
    camera_fps: float = 0.0
    _proc_window_start: float = field(default_factory=time.perf_counter)
    _proc_window_count: int = 0
    _cam_window_start: float = field(default_factory=time.perf_counter)
    _cam_window_count: int = 0

    def record_camera_frame(self) -> None:
        self.frames_from_camera += 1
        self._cam_window_count += 1
        elapsed = time.perf_counter() - self._cam_window_start
        if elapsed >= 1.0:
            self.camera_fps = self._cam_window_count / elapsed
            self._cam_window_start = time.perf_counter()
            self._cam_window_count = 0

    def record(self, inference_ms: float, e2e_ms: float) -> None:
        self.frames_processed += 1
        self.inference_ms.append(inference_ms)
        self.end_to_end_ms.append(e2e_ms)
        self._proc_window_count += 1
        elapsed = time.perf_counter() - self._proc_window_start
        if elapsed >= 1.0:
            self.processed_fps = self._proc_window_count / elapsed
            self._proc_window_start = time.perf_counter()
            self._proc_window_count = 0

    @property
    def last_fps(self) -> float:
        """Backward-compatible alias = processed FPS."""
        return self.processed_fps

    def summary(self) -> dict[str, Any]:
        inf = list(self.inference_ms)
        e2e = list(self.end_to_end_ms)

        def _pct(vals: list[float], p: float) -> float | None:
            if not vals:
                return None
            arr = np.asarray(vals, dtype=np.float64)
            return float(np.percentile(arr, p))

        return {
            "frames_processed": self.frames_processed,
            "frames_skipped": self.frames_skipped,
            "frames_from_camera": self.frames_from_camera,
            "camera_fps": self.camera_fps,
            "processed_fps": self.processed_fps,
            "fps": self.processed_fps,  # alias for older dashboard clients
            "inference_ms_avg": float(np.mean(inf)) if inf else None,
            "inference_ms_p95": _pct(inf, 95),
            "e2e_ms_avg": float(np.mean(e2e)) if e2e else None,
            "e2e_ms_p95": _pct(e2e, 95),
        }


@dataclass
class InferencePipeline:
    config: dict[str, Any] | None = None
    source: VideoSource | None = None
    use_synthetic_detections: bool = True
    on_insight: Callable[[FrameInsight], None] | None = None

    detector: PersonDetector | None = field(default=None, init=False)
    tracker: AnonymousTracker | None = field(default=None, init=False)
    processor: EventProcessor | None = field(default=None, init=False)
    metrics: PipelineMetrics = field(default_factory=PipelineMetrics)
    latest_insight: FrameInsight | None = field(default=None, init=False)
    latest_jpeg: bytes | None = field(default=None, init=False)
    mode: str = field(default="simulated", init=False)
    _running: bool = field(default=False, init=False)
    _frame_stride: int = field(default=1, init=False)
    _last_xyxy: np.ndarray = field(
        default_factory=lambda: np.zeros((0, 4), dtype=np.float32), init=False
    )
    _last_tids: np.ndarray = field(
        default_factory=lambda: np.zeros((0,), dtype=np.int32), init=False
    )

    def setup(self) -> None:
        settings = get_settings()
        cfg = self.config or load_yaml_config()
        self.config = cfg
        self._frame_stride = int(
            cfg.get("inference", {}).get("frame_stride", settings.frame_stride)
        )

        video_cfg = cfg.get("video", {})
        kind = video_cfg.get("source", "webcam")
        self.mode = "simulated" if kind == "synthetic" else "live"

        if self.source is None:
            self.source = create_video_source(
                kind=kind,
                path=video_cfg.get("path"),
                webcam_index=int(video_cfg.get("webcam_index", 0)),
                rtsp_url=video_cfg.get("rtsp_url"),
                reconnect_retries=int(video_cfg.get("reconnect_retries", 5)),
                reconnect_delay_seconds=float(video_cfg.get("reconnect_delay_seconds", 2.0)),
            )

        tables_cfg = load_tables_config(cfg.get("tables", {}).get("config_path"))
        fp = tables_cfg.get("floor_plan", {})
        w = int(fp.get("image_width", 1280))
        h = int(fp.get("image_height", 720))
        rois = load_table_rois(tables_cfg, w, h)
        tcfg = cfg.get("tables", {})
        ecfg = cfg.get("events", {})
        self.processor = EventProcessor(
            rois=rois,
            iou_threshold=float(tcfg.get("occupancy_iou_threshold", 0.12)),
            occupied_confirm_frames=int(tcfg.get("occupied_confirm_frames", 3)),
            vacant_confirm_frames=int(tcfg.get("vacant_confirm_frames", 8)),
            cleaning_candidate_idle_seconds=float(
                tcfg.get("cleaning_candidate_idle_seconds", 45)
            ),
            min_dwell_seconds_for_turnover=float(
                ecfg.get("min_dwell_seconds_for_turnover", 60)
            ),
            mode=self.mode,
        )

        icfg = cfg.get("inference", {})
        need_detector = not (kind == "synthetic" and self.use_synthetic_detections)
        if need_detector:
            self.detector = PersonDetector(
                model_path=icfg.get("model_path", settings.model_path),
                device=icfg.get("device", settings.inference_device),
                imgsz=int(icfg.get("imgsz", settings.inference_imgsz)),
                conf=float(icfg.get("conf_threshold", settings.inference_conf)),
                iou=float(icfg.get("iou_threshold", 0.45)),
                classes=list(icfg.get("classes", [0])),
                max_det=int(icfg.get("max_det", 50)),
                half=bool(icfg.get("half", True)),
                max_vram_fraction=settings.max_vram_fraction,
                backend=icfg.get("backend", "pytorch"),
                onnx_path=icfg.get("onnx_path"),
            )

        tcfg_track = cfg.get("tracking", {})
        self.tracker = AnonymousTracker(
            track_activation_threshold=float(tcfg_track.get("track_thresh", 0.25)),
            lost_track_buffer=int(tcfg_track.get("track_buffer", 45)),
            minimum_matching_threshold=float(tcfg_track.get("match_thresh", 0.25)),
            frame_rate=int(video_cfg.get("target_fps", 15)),
            min_hits=int(tcfg_track.get("min_hits", 2)),
            coast_emit_frames=int(tcfg_track.get("coast_emit_frames", 3)),
        )
        logger.info("Pipeline ready mode=%s source=%s zones=%d", self.mode, kind, len(rois))

    def _ensure_rois(self, width: int, height: int) -> None:
        assert self.processor is not None and self.config is not None
        rois = self.processor.rois
        if not rois:
            return
        max_x = max(float(r.polygon_px[:, 0].max()) for r in rois)
        max_y = max(float(r.polygon_px[:, 1].max()) for r in rois)
        if abs(max_x - width) > 2 or abs(max_y - height) > 2:
            tables_cfg = load_tables_config(self.config.get("tables", {}).get("config_path"))
            new_rois = load_table_rois(tables_cfg, width, height)
            # Rebuild machines for new polygons while preserving hysteresis where IDs match
            old = self.processor.machines
            self.processor.rois = new_rois
            self.processor.__post_init__()
            for zid, machine in self.processor.machines.items():
                if zid in old:
                    prev = old[zid]
                    machine.status = prev.status
                    machine.occupant_count = prev.occupant_count
                    machine.track_ids = prev.track_ids
                    machine.occupied_since = prev.occupied_since
                    machine.vacant_since = prev.vacant_since
                    machine.last_turnover_seconds = prev.last_turnover_seconds
                    machine._occupy_streak = prev._occupy_streak
                    machine._vacant_streak = prev._vacant_streak
                    machine._session_start = prev._session_start
                    machine._emitted_cleaning = prev._emitted_cleaning

    def _publish_preview(self, image_bgr: np.ndarray, tables: list | None = None) -> None:
        assert self.processor is not None
        annotated = annotate_frame(
            image_bgr,
            rois=self.processor.rois,
            tables=tables
            if tables is not None
            else (self.latest_insight.tables if self.latest_insight else None),
            xyxy=self._last_xyxy,
            tracker_ids=self._last_tids,
            mode=self.mode,
            fps=self.metrics.processed_fps or None,
        )
        try:
            self.latest_jpeg = encode_jpeg(annotated, quality=72)
        except Exception:  # noqa: BLE001
            logger.exception("Failed to encode preview JPEG")

    def process_frame(self, packet: FramePacket) -> FrameInsight | None:
        assert self.tracker is not None and self.processor is not None
        self.metrics.record_camera_frame()
        wall_ts = time.time()
        self._ensure_rois(packet.width, packet.height)

        if packet.frame_id % self._frame_stride != 0:
            self.metrics.frames_skipped += 1
            self._publish_preview(packet.image_bgr)
            return None

        t0 = time.perf_counter()
        inference_ms = 0.0
        if (
            self.use_synthetic_detections
            and packet.source == "synthetic"
            and hasattr(self.source, "ground_truth_detections")
        ):
            xyxy, conf = self.source.ground_truth_detections()  # type: ignore[union-attr]
            class_id = np.zeros((len(xyxy),), dtype=np.int32)
            inference_ms = 0.05
        else:
            assert self.detector is not None
            det = self.detector.predict(packet.image_bgr)
            xyxy, conf, class_id = det.xyxy, det.confidence, det.class_id
            inference_ms = det.inference_ms

        tracks = self.tracker.update(xyxy, conf, class_id)
        self._last_xyxy = tracks.xyxy
        self._last_tids = tracks.tracker_id
        insight = self.processor.process(
            timestamp=wall_ts,
            frame_id=packet.frame_id,
            xyxy=tracks.xyxy,
            tracker_ids=tracks.tracker_id,
        )
        e2e = (time.perf_counter() - t0) * 1000.0
        self.metrics.record(inference_ms, e2e)
        self.latest_insight = insight
        self._publish_preview(packet.image_bgr, tables=insight.tables)
        if self.on_insight:
            self.on_insight(insight)
        return insight

    def run(self, max_frames: int | None = None) -> Iterator[FrameInsight]:
        if self.source is None or self.processor is None:
            self.setup()
        assert self.source is not None
        self._running = True
        processed = 0
        try:
            for packet in self.source.frames():
                if not self._running:
                    break
                insight = self.process_frame(packet)
                if insight is not None:
                    yield insight
                    processed += 1
                    if max_frames is not None and processed >= max_frames:
                        break
        finally:
            self.stop()

    def stop(self) -> None:
        self._running = False
        if self.source is not None:
            try:
                self.source.release()
            except Exception:  # noqa: BLE001
                logger.exception("Error releasing video source")

    def health(self) -> dict[str, Any]:
        src_health = self.source.health() if self.source else {"opened": False}
        return {
            "running": self._running,
            "mode": self.mode,
            "metrics": self.metrics.summary(),
            "source": src_health,
            "latest_frame_id": self.latest_insight.frame_id if self.latest_insight else None,
        }
