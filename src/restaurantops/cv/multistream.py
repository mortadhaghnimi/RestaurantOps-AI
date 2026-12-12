"""Concurrent multi-stream inference with shared detector worker and backpressure.

Streams are logically independent (trackers, zones, IDs). Frames may be:
- synthetic replicas (scalability stress), or
- distinct file/webcam sources.

This module never claims physical multi-camera hardware unless sources differ.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from restaurantops.config import load_tables_config, load_yaml_config
from restaurantops.cv.detector import PersonDetector
from restaurantops.cv.rois import load_table_rois
from restaurantops.cv.tracker import AnonymousTracker
from restaurantops.cv.video_source import FramePacket
from restaurantops.events.processor import EventProcessor, FrameInsight
from restaurantops.synthetic.demo_generator import SyntheticVideoSource

logger = logging.getLogger(__name__)


@dataclass
class StreamStats:
    stream_id: str
    frames_submitted: int = 0
    frames_processed: int = 0
    frames_dropped: int = 0
    errors: int = 0
    inference_ms: list[float] = field(default_factory=list)
    e2e_ms: list[float] = field(default_factory=list)
    last_insight: FrameInsight | None = None

    def summary(self) -> dict[str, Any]:
        inf = self.inference_ms[-500:]
        e2e = self.e2e_ms[-500:]

        def avg(xs: list[float]) -> float | None:
            return float(sum(xs) / len(xs)) if xs else None

        def pct(xs: list[float], p: float) -> float | None:
            if not xs:
                return None
            arr = np.asarray(xs, dtype=np.float64)
            return float(np.percentile(arr, p))

        return {
            "stream_id": self.stream_id,
            "frames_submitted": self.frames_submitted,
            "frames_processed": self.frames_processed,
            "frames_dropped": self.frames_dropped,
            "errors": self.errors,
            "inference_ms_avg": avg(inf),
            "inference_ms_p50": pct(inf, 50),
            "inference_ms_p95": pct(inf, 95),
            "inference_ms_p99": pct(inf, 99),
            "e2e_ms_avg": avg(e2e),
            "e2e_ms_p95": pct(e2e, 95),
        }


@dataclass
class _Job:
    stream_id: str
    packet: FramePacket


class MultiStreamEngine:
    """Shared-GPU worker pool over N independent stream state machines."""

    def __init__(
        self,
        num_streams: int,
        *,
        queue_size: int = 8,
        workers: int = 1,
        use_yolo: bool = True,
        device: str = "auto",
        half: bool = False,
        imgsz: int = 416,
        backend: str = "pytorch",
        batch_size: int = 1,
        simulated_sources: bool = True,
        on_insight: Callable[[str, FrameInsight], None] | None = None,
    ) -> None:
        self.num_streams = num_streams
        self.queue_size = queue_size
        self.workers = max(1, workers)
        self.use_yolo = use_yolo
        self.batch_size = max(1, batch_size)
        self.simulated_sources = simulated_sources
        self.on_insight = on_insight
        self._stop = threading.Event()
        self._queues: dict[str, queue.Queue] = {}
        self._stats: dict[str, StreamStats] = {}
        self._trackers: dict[str, AnonymousTracker] = {}
        self._processors: dict[str, EventProcessor] = {}
        self._threads: list[threading.Thread] = []
        self._producer_threads: list[threading.Thread] = []
        self.detector: PersonDetector | None = None
        self._lock = threading.Lock()

        cfg = load_yaml_config()
        tables_cfg = load_tables_config(cfg.get("tables", {}).get("config_path"))
        fp = tables_cfg.get("floor_plan", {})
        w, h = int(fp.get("image_width", 640)), int(fp.get("image_height", 480))
        rois = load_table_rois(tables_cfg, w, h)
        tcfg = cfg.get("tables", {})

        for i in range(num_streams):
            sid = f"stream-{i:02d}"
            self._queues[sid] = queue.Queue(maxsize=queue_size)
            self._stats[sid] = StreamStats(stream_id=sid)
            self._trackers[sid] = AnonymousTracker()
            self._processors[sid] = EventProcessor(
                rois=rois,
                iou_threshold=float(tcfg.get("occupancy_iou_threshold", 0.12)),
                occupied_confirm_frames=int(tcfg.get("occupied_confirm_frames", 2)),
                vacant_confirm_frames=int(tcfg.get("vacant_confirm_frames", 6)),
                mode="simulated" if simulated_sources else "live",
            )

        if use_yolo:
            self.detector = PersonDetector(
                model_path=cfg.get("inference", {}).get("model_path", "data/models/yolov8n.pt"),
                device=device,
                imgsz=imgsz,
                conf=float(cfg.get("inference", {}).get("conf_threshold", 0.3)),
                half=half,
                backend=backend if backend in {"pytorch", "onnx"} else "pytorch",
            )
            self.detector.warmup(2)

    def start_producers(self, frames_per_stream: int | None = None, fps: float = 15.0) -> None:
        """Feed synthetic frames into each stream queue (scalability stress)."""

        def _produce(sid: str, seed: int) -> None:
            src = SyntheticVideoSource(fps=int(fps), max_frames=frames_per_stream, seed=seed)
            count = 0
            try:
                # Avoid realtime sleep — stress the engine
                while not self._stop.is_set():
                    if frames_per_stream is not None and count >= frames_per_stream:
                        break
                    t = count / max(1.0, fps)
                    image, xyxy, conf = src._render(t)
                    src._gt_boxes = [xyxy, conf]
                    packet = FramePacket(
                        frame_id=count,
                        timestamp=time.time(),
                        image_bgr=image,
                        source="synthetic",
                        width=src.width,
                        height=src.height,
                        gt_xyxy=xyxy,
                        gt_confidence=conf,
                    )
                    st = self._stats[sid]
                    st.frames_submitted += 1
                    try:
                        self._queues[sid].put(_Job(sid, packet), timeout=0.05)
                    except queue.Full:
                        st.frames_dropped += 1
                    count += 1
            except Exception:  # noqa: BLE001
                self._stats[sid].errors += 1
                logger.exception("Producer failed %s", sid)

        for i, sid in enumerate(self._queues):
            th = threading.Thread(target=_produce, args=(sid, 100 + i), daemon=True)
            th.start()
            self._producer_threads.append(th)

    def start_workers(self) -> None:
        for w in range(self.workers):
            th = threading.Thread(target=self._worker_loop, name=f"ms-worker-{w}", daemon=True)
            th.start()
            self._threads.append(th)

    def _worker_loop(self) -> None:
        round_robin = list(self._queues.keys())
        idx = 0
        while not self._stop.is_set():
            sid = round_robin[idx % len(round_robin)]
            idx += 1
            try:
                job: _Job = self._queues[sid].get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                self._process_job(job)
            except Exception:  # noqa: BLE001
                self._stats[sid].errors += 1
                logger.exception("Worker error on %s", sid)
            finally:
                self._queues[sid].task_done()

    def _process_job(self, job: _Job) -> None:
        sid = job.stream_id
        packet = job.packet
        st = self._stats[sid]
        t0 = time.perf_counter()
        if self.use_yolo and self.detector is not None:
            det = self.detector.predict(packet.image_bgr)
            xyxy, conf, cls, inf_ms = det.xyxy, det.confidence, det.class_id, det.inference_ms
        else:
            xyxy = (
                packet.gt_xyxy
                if packet.gt_xyxy is not None
                else np.zeros((0, 4), dtype=np.float32)
            )
            conf = (
                packet.gt_confidence
                if packet.gt_confidence is not None
                else np.zeros((0,), dtype=np.float32)
            )
            cls = np.zeros((len(xyxy),), dtype=np.int32)
            inf_ms = 0.05

        tracks = self._trackers[sid].update(xyxy, conf, cls)
        insight = self._processors[sid].process(
            timestamp=packet.timestamp,
            frame_id=packet.frame_id,
            xyxy=tracks.xyxy,
            tracker_ids=tracks.tracker_id,
        )
        e2e = (time.perf_counter() - t0) * 1000.0
        st.frames_processed += 1
        st.inference_ms.append(inf_ms)
        st.e2e_ms.append(e2e)
        st.last_insight = insight
        if self.on_insight:
            self.on_insight(sid, insight)

    def run_for_seconds(self, seconds: float, frames_per_stream: int | None = None) -> dict[str, Any]:
        self._stop.clear()
        self.start_workers()
        self.start_producers(frames_per_stream=frames_per_stream, fps=20.0)
        time.sleep(seconds)
        return self.stop()

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        for th in self._threads + self._producer_threads:
            th.join(timeout=2)
        self._threads.clear()
        self._producer_threads.clear()
        per_stream = {sid: st.summary() for sid, st in self._stats.items()}
        total_proc = sum(s["frames_processed"] for s in per_stream.values())
        total_drop = sum(s["frames_dropped"] for s in per_stream.values())
        total_err = sum(s["errors"] for s in per_stream.values())
        all_inf = [ms for st in self._stats.values() for ms in st.inference_ms]
        return {
            "num_streams": self.num_streams,
            "workers": self.workers,
            "queue_size": self.queue_size,
            "use_yolo": self.use_yolo,
            "simulated_sources": self.simulated_sources,
            "batch_size": self.batch_size,
            "frames_processed_total": total_proc,
            "frames_dropped_total": total_drop,
            "errors_total": total_err,
            "inference_ms_p95_all": float(np.percentile(all_inf, 95)) if all_inf else None,
            "streams": per_stream,
        }
