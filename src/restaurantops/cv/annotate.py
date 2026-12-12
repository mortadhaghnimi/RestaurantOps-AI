"""Draw real-camera tracking overlays: people circles/boxes + table status."""

from __future__ import annotations

import cv2
import numpy as np

from restaurantops.cv.rois import TableROI
from restaurantops.events.types import TableOccupancyState

_STATUS_BGR = {
    "occupied": (70, 160, 40),
    "vacant": (160, 140, 120),
    "cleaning_candidate": (0, 140, 220),
    "unknown": (150, 150, 150),
}

_STATUS_FILL = {
    "occupied": (90, 200, 120),
    "vacant": (200, 190, 180),
    "cleaning_candidate": (100, 190, 240),
    "unknown": (180, 180, 180),
}

# Distinct track colors (BGR)
_TRACK_COLORS = [
    (40, 90, 255),
    (40, 200, 120),
    (0, 180, 255),
    (220, 100, 40),
    (200, 60, 200),
    (60, 200, 220),
    (80, 80, 255),
    (180, 160, 40),
]


def annotate_frame(
    image_bgr: np.ndarray,
    *,
    rois: list[TableROI],
    tables: list[TableOccupancyState] | None,
    xyxy: np.ndarray,
    tracker_ids: np.ndarray,
    mode: str = "live",
    fps: float | None = None,
) -> np.ndarray:
    """Return a copy with table ROIs, person boxes, and track circles."""
    out = image_bgr.copy()
    h, w = out.shape[:2]
    status_by_id = {t.table_id: t for t in (tables or [])}

    # Tables first (under people)
    for roi in rois:
        st = status_by_id.get(roi.id)
        status = st.status.value if st else "unknown"
        pts = roi.polygon_px.astype(np.int32)
        fill = _STATUS_FILL.get(status, _STATUS_FILL["unknown"])
        stroke = _STATUS_BGR.get(status, _STATUS_BGR["unknown"])
        overlay = out.copy()
        alpha = 0.18 if roi.zone_type != "table" else 0.28
        cv2.fillPoly(overlay, [pts], fill)
        cv2.addWeighted(overlay, alpha, out, 1.0 - alpha, 0, out)
        thickness = 1 if roi.zone_type != "table" else 2
        cv2.polylines(out, [pts], True, stroke, thickness)
        cx = int(pts[:, 0].mean())
        cy = int(pts[:, 1].mean())
        if roi.zone_type != "table":
            label = f"{roi.label} [{roi.zone_type}]"
        elif st:
            label = f"{roi.label}: {status.replace('_', ' ')}"
            if st.occupant_count:
                label += f" ({st.occupant_count})"
        else:
            label = roi.label
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
        cv2.rectangle(out, (cx - tw // 2 - 4, cy - 18), (cx + tw // 2 + 4, cy + 4), (20, 25, 30), -1)
        cv2.putText(
            out,
            label,
            (cx - tw // 2, cy),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (240, 240, 240),
            1,
            cv2.LINE_AA,
        )

    # People: bounding box + circle on torso/foot + ID badge
    for i in range(len(xyxy)):
        x1, y1, x2, y2 = map(int, xyxy[i])
        tid = int(tracker_ids[i]) if i < len(tracker_ids) else -1
        color = _TRACK_COLORS[tid % len(_TRACK_COLORS)] if tid >= 0 else (0, 200, 255)

        cv2.rectangle(out, (x1, y1), (x2, y2), color, 2)

        # Circle centered on person (what you asked for — "cercles")
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        radius = max(12, int(0.28 * max(1, min(x2 - x1, y2 - y1))))
        cv2.circle(out, (cx, cy), radius, color, 2)
        cv2.circle(out, (cx, cy), 4, color, -1)

        # Footpoint marker (used for table association)
        foot = (cx, y2)
        cv2.circle(out, foot, 6, color, -1)

        tag = f"ID {tid}" if tid >= 0 else "person"
        (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)
        cv2.rectangle(out, (x1, max(0, y1 - 22)), (x1 + tw + 10, y1), color, -1)
        cv2.putText(
            out,
            tag,
            (x1 + 4, y1 - 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

    people = len(xyxy)
    countable = [t for t in (tables or []) if getattr(t, "counts_for_occupancy", True)]
    occupied = sum(1 for t in countable if t.status.value == "occupied")
    n_tables = len(countable) if countable else 0
    mode_tag = "SIMULATED" if mode == "simulated" else "LIVE CAMERA"
    hud = f"{mode_tag} · {mode} · people={people} · tables {occupied}/{n_tables}"
    if fps is not None:
        hud += f" · {fps:.1f} fps"
    cv2.rectangle(out, (0, 0), (w, 30), (20, 28, 38), -1)
    cv2.putText(
        out,
        hud,
        (10, 20),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.52,
        (230, 235, 240),
        1,
        cv2.LINE_AA,
    )
    return out


def encode_jpeg(image_bgr: np.ndarray, quality: int = 75) -> bytes:
    ok, buf = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("JPEG encode failed")
    return buf.tobytes()
