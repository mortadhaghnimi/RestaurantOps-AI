"""Per-zone temporal state machine with configurable hysteresis.

Observable: person detections associated with a zone ROI.
Inferred: cleaning_candidate after vacancy following a guest dwell.
Never claims a table is dirty or that service occurred without evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from restaurantops.events.types import (
    EvidenceLevel,
    OperationalEvent,
    TableOccupancyState,
    TableStatus,
)


@dataclass
class TableStateMachine:
    table_id: str
    label: str
    capacity: int
    occupied_confirm_frames: int = 3
    vacant_confirm_frames: int = 8
    cleaning_candidate_idle_seconds: float = 45.0
    min_dwell_seconds_for_turnover: float = 60.0
    zone_type: str = "table"
    counts_for_occupancy: bool = True
    # Only dining tables emit cleaning candidates / turnover by default
    emit_cleaning_candidates: bool = True
    emit_turnover: bool = True

    status: TableStatus = TableStatus.VACANT
    occupant_count: int = 0
    track_ids: list[int] = field(default_factory=list)
    occupied_since: float | None = None
    vacant_since: float | None = None
    last_turnover_seconds: float | None = None

    _occupy_streak: int = 0
    _vacant_streak: int = 0
    _session_start: float | None = None
    _emitted_cleaning: bool = False
    _event_seq: int = 0

    def _eid(self, event_type: str, timestamp: float) -> str:
        self._event_seq += 1
        return f"{self.table_id}:{event_type}:{self._event_seq}:{int(timestamp * 1000)}"

    def update(
        self,
        timestamp: float,
        associated_track_ids: list[int],
        mode: str = "live",
    ) -> tuple[TableOccupancyState, list[OperationalEvent]]:
        events: list[OperationalEvent] = []
        count = len(associated_track_ids)
        self.track_ids = list(associated_track_ids)
        self.occupant_count = count

        if count > 0:
            self._occupy_streak += 1
            self._vacant_streak = 0
        else:
            self._vacant_streak += 1
            self._occupy_streak = 0

        # Transition to occupied
        if (
            self.status
            in {TableStatus.VACANT, TableStatus.CLEANING_CANDIDATE, TableStatus.UNKNOWN}
            and self._occupy_streak >= self.occupied_confirm_frames
        ):
            self.status = TableStatus.OCCUPIED
            self.occupied_since = timestamp
            self.vacant_since = None
            self._session_start = timestamp
            self._emitted_cleaning = False
            events.append(
                OperationalEvent(
                    event_type="table_occupied",
                    timestamp=timestamp,
                    table_id=self.table_id,
                    evidence=EvidenceLevel.OBSERVED,
                    payload={
                        "occupant_count": count,
                        "track_ids": associated_track_ids,
                        "label": self.label,
                        "zone_type": self.zone_type,
                    },
                    mode=mode,  # type: ignore[arg-type]
                    event_id=self._eid("table_occupied", timestamp),
                )
            )

        # Transition to vacant
        if self.status == TableStatus.OCCUPIED and self._vacant_streak >= self.vacant_confirm_frames:
            dwell = None
            if self._session_start is not None:
                dwell = max(0.0, timestamp - self._session_start)
                if (
                    self.emit_turnover
                    and self.zone_type == "table"
                    and dwell >= self.min_dwell_seconds_for_turnover
                ):
                    self.last_turnover_seconds = dwell
                    events.append(
                        OperationalEvent(
                            event_type="table_turnover",
                            timestamp=timestamp,
                            table_id=self.table_id,
                            evidence=EvidenceLevel.OBSERVED,
                            payload={
                                "dwell_seconds": dwell,
                                "label": self.label,
                                "zone_type": self.zone_type,
                                "note": "Dwell from first confirmed occupancy to vacancy",
                            },
                            mode=mode,  # type: ignore[arg-type]
                            event_id=self._eid("table_turnover", timestamp),
                        )
                    )
            self.status = TableStatus.VACANT
            self.vacant_since = timestamp
            self.occupied_since = None
            events.append(
                OperationalEvent(
                    event_type="table_vacant",
                    timestamp=timestamp,
                    table_id=self.table_id,
                    evidence=EvidenceLevel.OBSERVED,
                    payload={
                        "dwell_seconds": dwell,
                        "label": self.label,
                        "zone_type": self.zone_type,
                    },
                    mode=mode,  # type: ignore[arg-type]
                    event_id=self._eid("table_vacant", timestamp),
                )
            )

        # Inferred cleaning candidate — never "dirty"
        if (
            self.emit_cleaning_candidates
            and self.zone_type == "table"
            and self.status == TableStatus.VACANT
            and self.vacant_since is not None
            and not self._emitted_cleaning
            and self.last_turnover_seconds is not None
            and (timestamp - self.vacant_since) >= self.cleaning_candidate_idle_seconds
        ):
            self.status = TableStatus.CLEANING_CANDIDATE
            self._emitted_cleaning = True
            events.append(
                OperationalEvent(
                    event_type="cleaning_candidate",
                    timestamp=timestamp,
                    table_id=self.table_id,
                    evidence=EvidenceLevel.INFERRED,
                    payload={
                        "idle_seconds": timestamp - self.vacant_since,
                        "prior_dwell_seconds": self.last_turnover_seconds,
                        "label": self.label,
                        "zone_type": self.zone_type,
                        "caveat": (
                            "Inferred from vacancy after a guest session. "
                            "Does not confirm the table is dirty or needs cleaning."
                        ),
                    },
                    mode=mode,  # type: ignore[arg-type]
                    event_id=self._eid("cleaning_candidate", timestamp),
                )
            )

        evidence = (
            EvidenceLevel.INFERRED
            if self.status == TableStatus.CLEANING_CANDIDATE
            else EvidenceLevel.OBSERVED
        )
        state = TableOccupancyState(
            table_id=self.table_id,
            label=self.label,
            capacity=self.capacity,
            status=self.status,
            occupant_count=self.occupant_count,
            track_ids=self.track_ids,
            occupied_since=self.occupied_since,
            vacant_since=self.vacant_since,
            last_turnover_seconds=self.last_turnover_seconds,
            evidence=evidence,
            notes=(
                "Cleaning candidate is inferred, not confirmed dirty."
                if self.status == TableStatus.CLEANING_CANDIDATE
                else ""
            ),
            zone_type=self.zone_type,
            counts_for_occupancy=self.counts_for_occupancy,
        )
        return state, events
