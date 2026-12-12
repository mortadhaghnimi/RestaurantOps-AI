"""Synthetic restaurant scene for pipeline demos without real CCTV.

Generates frames with a floor plan and moving person sprites, plus optional
ground-truth detections so the event engine can be tested without a detector.
"""

from __future__ import annotations

import argparse
import math
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import cv2
import numpy as np

from restaurantops.config import load_tables_config
from restaurantops.cv.rois import load_table_rois, normalized_to_pixels
from restaurantops.cv.video_source import FramePacket, VideoSource


@dataclass
class SyntheticAgent:
    agent_id: int
    table_index: int
    phase: float
    speed: float
    color: tuple[int, int, int]


@dataclass
class SyntheticVideoSource(VideoSource):
    width: int = 1280
    height: int = 720
    fps: int = 10
    max_frames: int | None = None
    seed: int = 42
    agents: list[SyntheticAgent] = field(default_factory=list)
    _frame_id: int = 0
    _started: float = field(default_factory=time.time)
    _tables_cfg: dict = field(default_factory=dict)
    _rois: list = field(default_factory=list)
    _gt_boxes: list[np.ndarray] = field(default_factory=list)

    def __post_init__(self) -> None:
        rng = np.random.default_rng(self.seed)
        self._tables_cfg = load_tables_config()
        # Prefer config canvas size when present
        fp = self._tables_cfg.get("floor_plan", {})
        self.width = int(fp.get("image_width", self.width))
        self.height = int(fp.get("image_height", self.height))
        self._rois = load_table_rois(self._tables_cfg, self.width, self.height)
        n_tables = max(1, len(self._rois))
        colors = [
            (40, 90, 220),
            (40, 180, 120),
            (200, 120, 40),
            (180, 60, 180),
            (60, 160, 220),
            (90, 90, 90),
        ]
        if not self.agents:
            # 4 agents cycling occupancy patterns across tables
            for i in range(4):
                self.agents.append(
                    SyntheticAgent(
                        agent_id=i + 1,
                        table_index=int(i % n_tables),
                        phase=float(rng.uniform(0, 2 * math.pi)),
                        speed=float(rng.uniform(0.15, 0.35)),
                        color=colors[i % len(colors)],
                    )
                )

    def _agent_center(self, agent: SyntheticAgent, t: float) -> tuple[float, float]:
        """Agents sit at a table for a while, then move to another."""
        cycle = 20.0  # seconds per sit/move cycle
        local = (t * agent.speed + agent.phase) % (2 * cycle)
        n = len(self._rois)
        table_idx = int((t * agent.speed + agent.phase) // cycle) % n
        agent.table_index = table_idx
        roi = self._rois[table_idx]
        cx = float(roi.polygon_px[:, 0].mean())
        cy = float(roi.polygon_px[:, 1].mean())
        if local < cycle * 0.7:
            # Sitting with small jitter
            jx = 12 * math.sin(t * 1.3 + agent.phase)
            jy = 8 * math.cos(t * 1.1 + agent.phase)
            return cx + jx, cy + jy
        # Walking toward next table
        next_idx = (table_idx + 1) % n
        nroi = self._rois[next_idx]
        nx = float(nroi.polygon_px[:, 0].mean())
        ny = float(nroi.polygon_px[:, 1].mean())
        alpha = (local - cycle * 0.7) / (cycle * 0.3)
        return cx + (nx - cx) * alpha, cy + (ny - cy) * alpha

    def _render(self, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        img = np.full((self.height, self.width, 3), 245, dtype=np.uint8)
        # subtle floor gradient
        for y in range(self.height):
            img[y, :, :] = (
                235 + int(10 * y / self.height),
                238 + int(8 * y / self.height),
                242,
            )

        # Draw tables
        for roi in self._rois:
            pts = roi.polygon_px.astype(np.int32)
            overlay = img.copy()
            cv2.fillPoly(overlay, [pts], (210, 220, 230))
            cv2.addWeighted(overlay, 0.55, img, 0.45, 0, img)
            cv2.polylines(img, [pts], True, (70, 90, 110), 2)
            cx = int(pts[:, 0].mean())
            cy = int(pts[:, 1].mean())
            cv2.putText(
                img,
                roi.label,
                (cx - 30, cy),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (40, 50, 60),
                2,
                cv2.LINE_AA,
            )

        # Entrance zone if present
        for z in self._tables_cfg.get("regions_of_interest", []):
            poly = normalized_to_pixels(z["polygon"], self.width, self.height).astype(np.int32)
            cv2.polylines(img, [poly], True, (120, 140, 160), 1)

        boxes = []
        confs = []
        for agent in self.agents:
            x, y = self._agent_center(agent, t)
            w, h = 36, 72
            x1, y1 = int(x - w / 2), int(y - h / 2)
            x2, y2 = int(x + w / 2), int(y + h / 2)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(self.width - 1, x2), min(self.height - 1, y2)
            # Person-like sprite (torso + head) — not for YOLO; GT boxes used in synthetic mode
            cv2.rectangle(img, (x1, y1 + 18), (x2, y2), agent.color, -1)
            cv2.circle(img, ((x1 + x2) // 2, y1 + 12), 12, agent.color, -1)
            cv2.putText(
                img,
                f"A{agent.agent_id}",
                (x1, y1 - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (30, 30, 30),
                1,
                cv2.LINE_AA,
            )
            boxes.append([x1, y1, x2, y2])
            confs.append(0.95)

        xyxy = np.asarray(boxes, dtype=np.float32) if boxes else np.zeros((0, 4), dtype=np.float32)
        confidence = np.asarray(confs, dtype=np.float32)
        self._gt_boxes = [xyxy, confidence]
        # Banner
        cv2.rectangle(img, (0, 0), (self.width, 36), (30, 40, 55), -1)
        cv2.putText(
            img,
            "RestaurantOps SYNTHETIC DEMO — not real surveillance",
            (16, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (230, 235, 240),
            2,
            cv2.LINE_AA,
        )
        return img, xyxy, confidence

    def frames(self) -> Iterator[FramePacket]:
        self._started = time.time()
        self._frame_id = 0
        while self.max_frames is None or self._frame_id < self.max_frames:
            t = self._frame_id / float(self.fps)
            image, _, _ = self._render(t)
            yield FramePacket(
                frame_id=self._frame_id,
                timestamp=time.time(),
                image_bgr=image,
                source="synthetic",
                width=self.width,
                height=self.height,
            )
            self._frame_id += 1
            time.sleep(max(0.0, 1.0 / self.fps))

    def ground_truth_detections(self) -> tuple[np.ndarray, np.ndarray]:
        if not self._gt_boxes:
            return np.zeros((0, 4), dtype=np.float32), np.zeros((0,), dtype=np.float32)
        return self._gt_boxes[0], self._gt_boxes[1]

    def release(self) -> None:
        return None

    def health(self) -> dict:
        return {
            "source": "synthetic",
            "opened": True,
            "frames_read": self._frame_id,
            "last_error": None,
            "is_stream": True,
            "width": self.width,
            "height": self.height,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview synthetic restaurant demo frames")
    parser.add_argument("--frames", type=int, default=50)
    parser.add_argument("--out", type=str, default="data/samples/synthetic_preview.jpg")
    args = parser.parse_args()
    src = SyntheticVideoSource(max_frames=args.frames, fps=10)
    last = None
    for packet in src.frames():
        last = packet
    src.release()
    if last is not None:
        from pathlib import Path

        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(args.out, last.image_bgr)
        print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
