"""Person detection via Ultralytics YOLO / optional ONNX Runtime.

License note: Ultralytics YOLOv8 is AGPL-3.0. See docs/architecture.md.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from restaurantops.config import project_root
from restaurantops.cv.device import resolve_device

logger = logging.getLogger(__name__)

BackendName = Literal["pytorch", "onnx"]


@dataclass
class DetectionBatch:
    xyxy: np.ndarray
    confidence: np.ndarray
    class_id: np.ndarray
    inference_ms: float
    backend: str = "pytorch"
    precision: str = "fp32"


class PersonDetector:
    """Person detector with PyTorch (FP32/FP16) and optional ONNX backends."""

    def __init__(
        self,
        model_path: str = "data/models/yolov8n.pt",
        device: str = "auto",
        imgsz: int = 640,
        conf: float = 0.35,
        iou: float = 0.45,
        classes: list[int] | None = None,
        max_det: int = 50,
        half: bool = False,
        max_vram_fraction: float = 0.7,
        backend: BackendName = "pytorch",
        onnx_path: str | None = None,
    ) -> None:
        self.imgsz = imgsz
        self.conf = conf
        self.iou = iou
        self.classes = classes if classes is not None else [0]
        self.max_det = max_det
        self.half = half
        self.backend = backend
        self.device = resolve_device(device, max_vram_fraction)
        self.precision = "fp16" if (half and self.device == "cuda" and backend == "pytorch") else "fp32"
        self.model: Any = None
        self._onnx_session: Any = None
        self._onnx_input_name: str | None = None
        self._model_path = model_path
        self._onnx_path = onnx_path

        if backend == "onnx":
            self._load_onnx(onnx_path or self._default_onnx_path(model_path))
        else:
            self.model = self._load_pytorch(model_path)

    def _default_onnx_path(self, model_path: str) -> str:
        p = Path(model_path)
        if not p.is_absolute():
            p = project_root() / p
        return str(p.with_suffix(".onnx"))

    def _load_pytorch(self, model_path: str) -> Any:
        from ultralytics import YOLO

        path = Path(model_path)
        if not path.is_absolute():
            path = project_root() / path
        weights = str(path) if path.exists() else (path.name or "yolov8n.pt")
        if not path.exists():
            logger.info("Model weights not found at %s; using %s (auto-download)", path, weights)
        model = YOLO(weights)
        logger.info(
            "Loaded PyTorch detector weights=%s device=%s imgsz=%d precision=%s",
            weights,
            self.device,
            self.imgsz,
            self.precision,
        )
        return model

    def _load_onnx(self, onnx_path: str) -> None:
        import onnxruntime as ort

        path = Path(onnx_path)
        if not path.is_absolute():
            path = project_root() / path
        if not path.exists():
            raise FileNotFoundError(
                f"ONNX model not found: {path}. Run scripts/export_onnx.py first."
            )
        providers: list[str] = []
        if self.device == "cuda":
            providers.append("CUDAExecutionProvider")
        providers.append("CPUExecutionProvider")
        self._onnx_session = ort.InferenceSession(str(path), providers=providers)
        self._onnx_input_name = self._onnx_session.get_inputs()[0].name
        active = self._onnx_session.get_providers()
        logger.info("Loaded ONNX detector path=%s providers=%s", path, active)
        # Also keep ultralytics wrapper for NMS postprocess convenience when possible
        try:
            from ultralytics import YOLO

            self.model = YOLO(str(path))
        except Exception:  # noqa: BLE001
            self.model = None

    def warmup(self, runs: int = 3) -> None:
        blank = np.zeros((self.imgsz, self.imgsz, 3), dtype=np.uint8)
        for _ in range(max(1, runs)):
            self.predict(blank)

    def predict(self, frame_bgr: np.ndarray) -> DetectionBatch:
        if self.backend == "onnx" and self.model is not None:
            return self._predict_ultralytics(frame_bgr, backend="onnx")
        if self.backend == "onnx":
            return self._predict_onnx_raw(frame_bgr)
        return self._predict_ultralytics(frame_bgr, backend="pytorch")

    def _predict_ultralytics(self, frame_bgr: np.ndarray, backend: str) -> DetectionBatch:
        assert self.model is not None
        t0 = time.perf_counter()
        results = self.model.predict(
            source=frame_bgr,
            imgsz=self.imgsz,
            conf=self.conf,
            iou=self.iou,
            classes=self.classes,
            max_det=self.max_det,
            device=self.device,
            half=self.half and self.device == "cuda" and backend == "pytorch",
            verbose=False,
        )
        inference_ms = (time.perf_counter() - t0) * 1000.0
        r0 = results[0]
        if r0.boxes is None or len(r0.boxes) == 0:
            empty = np.zeros((0, 4), dtype=np.float32)
            return DetectionBatch(
                xyxy=empty,
                confidence=np.zeros((0,), dtype=np.float32),
                class_id=np.zeros((0,), dtype=np.int32),
                inference_ms=inference_ms,
                backend=backend,
                precision=self.precision,
            )
        xyxy = r0.boxes.xyxy.cpu().numpy().astype(np.float32)
        conf = r0.boxes.conf.cpu().numpy().astype(np.float32)
        cls = r0.boxes.cls.cpu().numpy().astype(np.int32)
        return DetectionBatch(
            xyxy=xyxy,
            confidence=conf,
            class_id=cls,
            inference_ms=inference_ms,
            backend=backend,
            precision=self.precision,
        )

    def _predict_onnx_raw(self, frame_bgr: np.ndarray) -> DetectionBatch:
        """Minimal ONNX path when Ultralytics ONNX wrapper is unavailable."""
        import cv2

        assert self._onnx_session is not None and self._onnx_input_name is not None
        t0 = time.perf_counter()
        img = cv2.resize(frame_bgr, (self.imgsz, self.imgsz))
        blob = img[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        blob = np.expand_dims(blob, 0)
        outputs = self._onnx_session.run(None, {self._onnx_input_name: blob})
        inference_ms = (time.perf_counter() - t0) * 1000.0
        # Without full NMS decode this returns empty — prefer ultralytics wrapper.
        logger.warning("Raw ONNX decode without Ultralytics NMS is limited; returning empty set")
        _ = outputs
        empty = np.zeros((0, 4), dtype=np.float32)
        return DetectionBatch(
            xyxy=empty,
            confidence=np.zeros((0,), dtype=np.float32),
            class_id=np.zeros((0,), dtype=np.int32),
            inference_ms=inference_ms,
            backend="onnx",
            precision=self.precision,
        )

    def predict_batch(self, frames_bgr: list[np.ndarray]) -> list[DetectionBatch]:
        """Batched inference when backend supports it; else sequential."""
        if not frames_bgr:
            return []
        if self.backend == "pytorch" and self.model is not None and len(frames_bgr) > 1:
            t0 = time.perf_counter()
            results = self.model.predict(
                source=frames_bgr,
                imgsz=self.imgsz,
                conf=self.conf,
                iou=self.iou,
                classes=self.classes,
                max_det=self.max_det,
                device=self.device,
                half=self.half and self.device == "cuda",
                verbose=False,
            )
            total_ms = (time.perf_counter() - t0) * 1000.0
            per = total_ms / max(1, len(results))
            out: list[DetectionBatch] = []
            for r0 in results:
                if r0.boxes is None or len(r0.boxes) == 0:
                    empty = np.zeros((0, 4), dtype=np.float32)
                    out.append(
                        DetectionBatch(
                            xyxy=empty,
                            confidence=np.zeros((0,), dtype=np.float32),
                            class_id=np.zeros((0,), dtype=np.int32),
                            inference_ms=per,
                            backend="pytorch",
                            precision=self.precision,
                        )
                    )
                    continue
                out.append(
                    DetectionBatch(
                        xyxy=r0.boxes.xyxy.cpu().numpy().astype(np.float32),
                        confidence=r0.boxes.conf.cpu().numpy().astype(np.float32),
                        class_id=r0.boxes.cls.cpu().numpy().astype(np.int32),
                        inference_ms=per,
                        backend="pytorch",
                        precision=self.precision,
                    )
                )
            return out
        return [self.predict(f) for f in frames_bgr]
