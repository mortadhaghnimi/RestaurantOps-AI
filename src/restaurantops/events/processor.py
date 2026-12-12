"""Frame-level event processor: associates tracks to zones and runs state machines."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from restaurantops.cv.rois import TableROI, assign_tracks_to_zones
from restaurantops.events.state_machine import TableStateMachine
from restaurantops.events.types import OperationalEvent, TableOccupancyState


@dataclass
class FrameInsight:
    timestamp: float
    frame_id: int
    person_count: int
    tables: list[TableOccupancyState]
    events: list[OperationalEvent]
    occupied_tables: int
    vacant_tables: int
    cleaning_candidates: int
    occupancy_pct: float
    table_count: int = 0
    mode: str = "live"


@dataclass
class EventProcessor:
    rois: list[TableROI]
    iou_threshold: float = 0.12
    occupied_confirm_frames: int = 3
    vacant_confirm_frames: int = 8
    cleaning_candidate_idle_seconds: float = 45.0
    min_dwell_seconds_for_turnover: float = 60.0
    mode: str = "live"
    machines: dict[str, TableStateMachine] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for roi in self.rois:
            is_table = roi.zone_type == "table"
            self.machines[roi.id] = TableStateMachine(
                table_id=roi.id,
                label=roi.label,
                capacity=roi.capacity,
                occupied_confirm_frames=self.occupied_confirm_frames,
                vacant_confirm_frames=self.vacant_confirm_frames,
                cleaning_candidate_idle_seconds=self.cleaning_candidate_idle_seconds,
                min_dwell_seconds_for_turnover=self.min_dwell_seconds_for_turnover,
                zone_type=roi.zone_type,
                counts_for_occupancy=roi.counts_for_occupancy,
                emit_cleaning_candidates=is_table,
                emit_turnover=is_table,
            )

    def process(
        self,
        timestamp: float,
        frame_id: int,
        xyxy: np.ndarray,
        tracker_ids: np.ndarray,
    ) -> FrameInsight:
        associations = assign_tracks_to_zones(
            xyxy, tracker_ids, self.rois, self.iou_threshold
        )

        states: list[TableOccupancyState] = []
        events: list[OperationalEvent] = []
        for roi in self.rois:
            state, evs = self.machines[roi.id].update(
                timestamp=timestamp,
                associated_track_ids=associations[roi.id],
                mode=self.mode,
            )
            states.append(state)
            events.extend(evs)

        # Occupancy % uses dining tables only (counts_for_occupancy)
        countable = [s for s in states if s.counts_for_occupancy]
        occupied = sum(1 for s in countable if s.status.value == "occupied")
        vacant = sum(
            1
            for s in countable
            if s.status.value in {"vacant", "cleaning_candidate"}
        )
        cleaning = sum(
            1 for s in countable if s.status.value == "cleaning_candidate"
        )
        total = max(1, len(countable))
        return FrameInsight(
            timestamp=timestamp,
            frame_id=frame_id,
            person_count=int(len(xyxy)),
            tables=states,
            events=events,
            occupied_tables=occupied,
            vacant_tables=vacant,
            cleaning_candidates=cleaning,
            occupancy_pct=100.0 * occupied / total,
            table_count=len(countable),
            mode=self.mode,
        )
