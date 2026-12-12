"""Anonymous multi-object tracking via greedy IoU + constant-velocity coasting.

Track IDs are ephemeral session-scoped integers — not persistent identities.
No facial recognition or biometric linkage is performed.

Improvements vs naive IoU matching:
- Predict bbox with constant-velocity prior before matching (occlusion / missed det)
- Keep recently unmatched tracks alive for ``lost_track_buffer`` frames
- Optionally emit coasting tracks briefly so occupancy does not flicker
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class TrackBatch:
    xyxy: np.ndarray
    confidence: np.ndarray
    class_id: np.ndarray
    tracker_id: np.ndarray


def _iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)), dtype=np.float32)
    out = np.zeros((len(a), len(b)), dtype=np.float32)
    for i, box in enumerate(a):
        x1 = np.maximum(box[0], b[:, 0])
        y1 = np.maximum(box[1], b[:, 1])
        x2 = np.minimum(box[2], b[:, 2])
        y2 = np.minimum(box[3], b[:, 3])
        inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
        area_a = np.maximum(0.0, box[2] - box[0]) * np.maximum(0.0, box[3] - box[1])
        area_b = np.maximum(0.0, b[:, 2] - b[:, 0]) * np.maximum(0.0, b[:, 3] - b[:, 1])
        union = area_a + area_b - inter
        out[i] = np.where(union > 0, inter / union, 0.0)
    return out


@dataclass
class _Track:
    track_id: int
    xyxy: np.ndarray
    confidence: float
    class_id: int
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(4, dtype=np.float32))
    hits: int = 1
    age: int = 1
    time_since_update: int = 0

    def predicted_xyxy(self) -> np.ndarray:
        return (self.xyxy + self.velocity).astype(np.float32)


@dataclass
class AnonymousTracker:
    """Lightweight greedy IoU tracker with velocity coasting."""

    track_activation_threshold: float = 0.25
    lost_track_buffer: int = 45
    minimum_matching_threshold: float = 0.25
    frame_rate: int = 15
    min_hits: int = 2
    # Emit tracks unmatched for up to this many frames (occupancy stability)
    coast_emit_frames: int = 3
    velocity_smoothing: float = 0.7
    _next_id: int = 1
    _tracks: list[_Track] = field(default_factory=list)

    def update(
        self,
        xyxy: np.ndarray,
        confidence: np.ndarray,
        class_id: np.ndarray,
    ) -> TrackBatch:
        if xyxy is None or len(xyxy) == 0:
            xyxy = np.zeros((0, 4), dtype=np.float32)
            confidence = np.zeros((0,), dtype=np.float32)
            class_id = np.zeros((0,), dtype=np.int32)

        for tr in self._tracks:
            tr.age += 1
            tr.time_since_update += 1
            # Coast prediction forward while unmatched
            if tr.time_since_update > 0:
                tr.xyxy = tr.predicted_xyxy()

        matched_det: set[int] = set()
        matched_tr: set[int] = set()

        if len(self._tracks) and len(xyxy):
            predicted = np.stack([t.predicted_xyxy() for t in self._tracks], axis=0)
            ious = _iou_matrix(predicted, xyxy.astype(np.float32))
            candidates: list[tuple[float, int, int]] = []
            for ti in range(ious.shape[0]):
                for di in range(ious.shape[1]):
                    if ious[ti, di] >= self.minimum_matching_threshold:
                        candidates.append((float(ious[ti, di]), ti, di))
            candidates.sort(reverse=True)
            alpha = float(self.velocity_smoothing)
            for _, ti, di in candidates:
                if ti in matched_tr or di in matched_det:
                    continue
                tr = self._tracks[ti]
                new_box = xyxy[di].astype(np.float32)
                delta = new_box - tr.xyxy
                tr.velocity = (alpha * tr.velocity + (1.0 - alpha) * delta).astype(np.float32)
                tr.xyxy = new_box
                tr.confidence = float(confidence[di]) if len(confidence) else 0.0
                tr.class_id = int(class_id[di]) if len(class_id) else 0
                tr.hits += 1
                tr.time_since_update = 0
                matched_tr.add(ti)
                matched_det.add(di)

        for di in range(len(xyxy)):
            if di in matched_det:
                continue
            conf = float(confidence[di]) if len(confidence) else 0.0
            if conf < self.track_activation_threshold and len(confidence):
                continue
            self._tracks.append(
                _Track(
                    track_id=self._next_id,
                    xyxy=xyxy[di].astype(np.float32),
                    confidence=conf,
                    class_id=int(class_id[di]) if len(class_id) else 0,
                )
            )
            self._next_id += 1

        self._tracks = [
            t for t in self._tracks if t.time_since_update <= self.lost_track_buffer
        ]

        live = [
            t
            for t in self._tracks
            if t.hits >= self.min_hits
            and t.time_since_update <= self.coast_emit_frames
        ]
        if not live:
            empty = np.zeros((0, 4), dtype=np.float32)
            z = np.zeros((0,), dtype=np.float32)
            return TrackBatch(
                xyxy=empty,
                confidence=z,
                class_id=z.astype(np.int32),
                tracker_id=z.astype(np.int32),
            )
        return TrackBatch(
            xyxy=np.stack([t.xyxy for t in live], axis=0).astype(np.float32),
            confidence=np.asarray([t.confidence for t in live], dtype=np.float32),
            class_id=np.asarray([t.class_id for t in live], dtype=np.int32),
            tracker_id=np.asarray([t.track_id for t in live], dtype=np.int32),
        )

    def reset(self) -> None:
        self._tracks.clear()
        self._next_id = 1
