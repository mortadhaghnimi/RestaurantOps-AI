"""Spatial zone geometry helpers using normalized polygons.

Zones are typed (table / entrance / waiting / service). Only zones with
``counts_for_occupancy=True`` (typically dining tables) enter occupancy %.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

ZoneType = Literal["table", "entrance", "waiting", "service", "other"]


@dataclass
class TableROI:
    id: str
    label: str
    capacity: int
    polygon_px: np.ndarray
    zone_type: ZoneType = "table"
    counts_for_occupancy: bool = True

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = self.polygon_px[:, 0]
        ys = self.polygon_px[:, 1]
        return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())


def normalized_to_pixels(
    polygon_norm: list[list[float]],
    width: int,
    height: int,
) -> np.ndarray:
    arr = np.asarray(polygon_norm, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError("polygon must be Nx2")
    out = arr.copy()
    out[:, 0] *= width
    out[:, 1] *= height
    return out


def _parse_zone(raw: dict, width: int, height: int) -> TableROI:
    ztype = str(raw.get("zone_type") or raw.get("type") or "table").lower()
    if ztype not in {"table", "entrance", "waiting", "service", "other"}:
        ztype = "other"
    # Default: only dining tables count toward occupancy %
    default_count = ztype == "table"
    counts = bool(raw.get("counts_for_occupancy", default_count))
    if ztype != "table":
        counts = bool(raw.get("counts_for_occupancy", False))
    return TableROI(
        id=str(raw["id"]),
        label=str(raw.get("label", raw["id"])),
        capacity=int(raw.get("capacity", 2 if ztype == "table" else 0)),
        polygon_px=normalized_to_pixels(raw["polygon"], width, height),
        zone_type=ztype,  # type: ignore[arg-type]
        counts_for_occupancy=counts,
    )


def load_table_rois(tables_cfg: dict, width: int, height: int) -> list[TableROI]:
    """Load zones from `zones`, legacy `tables`, and `regions_of_interest`."""
    rois: list[TableROI] = []
    seen: set[str] = set()

    for key, default_type in (
        ("zones", None),
        ("tables", "table"),
        ("regions_of_interest", None),
    ):
        for raw in tables_cfg.get(key, []) or []:
            item = dict(raw)
            if default_type and "zone_type" not in item and "type" not in item:
                item["zone_type"] = default_type
            # regions_of_interest historically used type: zone
            if key == "regions_of_interest" and item.get("type") == "zone":
                item["zone_type"] = item.get("zone_type", "entrance")
            zid = str(item["id"])
            if zid in seen:
                continue
            seen.add(zid)
            rois.append(_parse_zone(item, width, height))
    return rois


def footpoint(xyxy: np.ndarray) -> tuple[float, float]:
    """Bottom-center of the person bbox — preferred spatial occupancy anchor."""
    x1, y1, x2, y2 = map(float, xyxy)
    return (x1 + x2) / 2.0, y2


def bbox_roi_iou(xyxy: np.ndarray, polygon_px: np.ndarray) -> float:
    x1, y1, x2, y2 = map(float, xyxy)
    rx1, ry1, rx2, ry2 = (
        float(polygon_px[:, 0].min()),
        float(polygon_px[:, 1].min()),
        float(polygon_px[:, 0].max()),
        float(polygon_px[:, 1].max()),
    )
    ix1, iy1 = max(x1, rx1), max(y1, ry1)
    ix2, iy2 = min(x2, rx2), min(y2, ry2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_box = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_roi = max(0.0, rx2 - rx1) * max(0.0, ry2 - ry1)
    union = area_box + area_roi - inter
    return float(inter / union) if union > 0 else 0.0


def point_in_polygon(x: float, y: float, polygon_px: np.ndarray) -> bool:
    pts = polygon_px
    n = len(pts)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(pts[i, 0]), float(pts[i, 1])
        xj, yj = float(pts[j, 0]), float(pts[j, 1])
        intersect = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-9) + xi
        )
        if intersect:
            inside = not inside
        j = i
    return inside


def association_score(
    xyxy: np.ndarray,
    polygon_px: np.ndarray,
    iou_threshold: float = 0.12,
) -> float:
    """Score person↔zone association. Higher is better. 0 = no association.

    Prefers footpoint-in-polygon (seated/standing anchor) over bbox IoU.
    """
    fx, fy = footpoint(xyxy)
    if point_in_polygon(fx, fy, polygon_px):
        # Bonus by how central the foot is (reduces edge flicker)
        rx1, ry1, rx2, ry2 = (
            float(polygon_px[:, 0].min()),
            float(polygon_px[:, 1].min()),
            float(polygon_px[:, 0].max()),
            float(polygon_px[:, 1].max()),
        )
        cx, cy = (rx1 + rx2) / 2.0, (ry1 + ry2) / 2.0
        diag = max(1.0, ((rx2 - rx1) ** 2 + (ry2 - ry1) ** 2) ** 0.5)
        centrality = 1.0 - min(1.0, (((fx - cx) ** 2 + (fy - cy) ** 2) ** 0.5) / diag)
        return 1.0 + 0.25 * centrality
    iou = bbox_roi_iou(xyxy, polygon_px)
    if iou >= iou_threshold:
        return float(iou)
    return 0.0


def person_associated_with_table(
    xyxy: np.ndarray,
    polygon_px: np.ndarray,
    iou_threshold: float = 0.15,
) -> bool:
    return association_score(xyxy, polygon_px, iou_threshold) > 0.0


def assign_tracks_to_zones(
    xyxy: np.ndarray,
    tracker_ids: np.ndarray,
    rois: list[TableROI],
    iou_threshold: float = 0.12,
) -> dict[str, list[int]]:
    """Assign each track to at most one zone using best association score.

    Prevents duplicate occupancy across overlapping regions.
    """
    associations: dict[str, list[int]] = {roi.id: [] for roi in rois}
    if len(xyxy) == 0 or not rois:
        return associations

    for i in range(len(xyxy)):
        tid = int(tracker_ids[i]) if i < len(tracker_ids) else -1
        box = xyxy[i]
        best_id: str | None = None
        best_score = 0.0
        best_is_table = False
        for roi in rois:
            score = association_score(box, roi.polygon_px, iou_threshold)
            if score <= 0:
                continue
            # Prefer table zones when scores are close (keep entrance from stealing seats)
            is_table = roi.zone_type == "table"
            better = score > best_score + 1e-6
            tie_prefer_table = abs(score - best_score) <= 1e-6 and is_table and not best_is_table
            if better or tie_prefer_table:
                best_score = score
                best_id = roi.id
                best_is_table = is_table
        if best_id is not None:
            associations[best_id].append(tid)
    return associations
