"""Occupancy must exclude entrance / non-table zones."""

import numpy as np

from restaurantops.cv.rois import TableROI, assign_tracks_to_zones, load_table_rois
from restaurantops.events.processor import EventProcessor

WEBCAM_CFG = {
    "zones": [
        {
            "id": "T1",
            "label": "Table 1",
            "zone_type": "table",
            "capacity": 2,
            "counts_for_occupancy": True,
            "polygon": [[0.0, 0.0], [0.5, 0.0], [0.5, 0.5], [0.0, 0.5]],
        },
        {
            "id": "T2",
            "label": "Table 2",
            "zone_type": "table",
            "capacity": 2,
            "counts_for_occupancy": True,
            "polygon": [[0.5, 0.0], [1.0, 0.0], [1.0, 0.5], [0.5, 0.5]],
        },
        {
            "id": "T3",
            "label": "Table 3",
            "zone_type": "table",
            "capacity": 2,
            "counts_for_occupancy": True,
            "polygon": [[0.0, 0.5], [0.33, 0.5], [0.33, 1.0], [0.0, 1.0]],
        },
        {
            "id": "T4",
            "label": "Table 4",
            "zone_type": "table",
            "capacity": 2,
            "counts_for_occupancy": True,
            "polygon": [[0.33, 0.5], [0.66, 0.5], [0.66, 1.0], [0.33, 1.0]],
        },
        {
            "id": "T5",
            "label": "Table 5",
            "zone_type": "table",
            "capacity": 2,
            "counts_for_occupancy": True,
            "polygon": [[0.66, 0.5], [1.0, 0.5], [1.0, 1.0], [0.66, 1.0]],
        },
        {
            "id": "ENT",
            "label": "Entrance",
            "zone_type": "entrance",
            "capacity": 0,
            "counts_for_occupancy": False,
            "polygon": [[0.8, 0.0], [1.0, 0.0], [1.0, 0.2], [0.8, 0.2]],
        },
    ]
}


def test_load_zones_marks_entrance_excluded():
    rois = load_table_rois(WEBCAM_CFG, 100, 100)
    assert len(rois) == 6
    tables = [r for r in rois if r.counts_for_occupancy]
    assert len(tables) == 5
    ent = next(r for r in rois if r.id == "ENT")
    assert ent.zone_type == "entrance"
    assert ent.counts_for_occupancy is False


def test_one_occupied_table_is_20_percent_not_17():
    rois = load_table_rois(WEBCAM_CFG, 100, 100)
    proc = EventProcessor(
        rois=rois,
        occupied_confirm_frames=1,
        vacant_confirm_frames=1,
    )
    # Person footpoint inside Table 1 (center ~25,25 of 100x100)
    xyxy = np.array([[10, 5, 40, 40]], dtype=np.float32)
    tids = np.array([1], dtype=np.int32)
    insight = proc.process(timestamp=1.0, frame_id=0, xyxy=xyxy, tracker_ids=tids)
    assert insight.table_count == 5
    assert insight.occupied_tables == 1
    assert abs(insight.occupancy_pct - 20.0) < 1e-6


def test_no_duplicate_assignment_overlapping_zones():
    # Two overlapping tables; person should map to exactly one
    rois = [
        TableROI(
            id="A",
            label="A",
            capacity=2,
            polygon_px=np.array([[0, 0], [100, 0], [100, 100], [0, 100]], dtype=np.float32),
            zone_type="table",
            counts_for_occupancy=True,
        ),
        TableROI(
            id="B",
            label="B",
            capacity=2,
            polygon_px=np.array([[50, 50], [150, 50], [150, 150], [50, 150]], dtype=np.float32),
            zone_type="table",
            counts_for_occupancy=True,
        ),
    ]
    xyxy = np.array([[60, 40, 90, 80]], dtype=np.float32)  # foot at (75, 80) in both
    tids = np.array([7], dtype=np.int32)
    assoc = assign_tracks_to_zones(xyxy, tids, rois, iou_threshold=0.05)
    assigned = sum(1 for v in assoc.values() if v)
    assert assigned == 1
