"""Structured operational events.

Evidence levels:
- observed: directly supported by detections / ROI association
- inferred: heuristic conclusion that may be wrong (e.g. cleaning candidate)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Literal


class EvidenceLevel(str, Enum):
    OBSERVED = "observed"
    INFERRED = "inferred"


class TableStatus(str, Enum):
    VACANT = "vacant"
    OCCUPIED = "occupied"
    UNKNOWN = "unknown"
    # Cleaning is never asserted as fact — only as a candidate.
    CLEANING_CANDIDATE = "cleaning_candidate"


@dataclass
class TableOccupancyState:
    table_id: str
    label: str
    capacity: int
    status: TableStatus
    occupant_count: int
    track_ids: list[int] = field(default_factory=list)
    occupied_since: float | None = None
    vacant_since: float | None = None
    last_turnover_seconds: float | None = None
    evidence: EvidenceLevel = EvidenceLevel.OBSERVED
    notes: str = ""
    zone_type: str = "table"
    counts_for_occupancy: bool = True

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        d["evidence"] = self.evidence.value
        return d


@dataclass
class OperationalEvent:
    event_type: str
    timestamp: float
    table_id: str | None
    evidence: EvidenceLevel
    payload: dict[str, Any] = field(default_factory=dict)
    mode: Literal["live", "simulated", "historical"] = "live"
    event_id: str = ""

    def fingerprint(self) -> str:
        """Stable key for deduplication within a short window."""
        if self.event_id:
            return self.event_id
        return f"{self.event_type}|{self.table_id}|{self.evidence.value}|{round(self.timestamp, 1)}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type,
            "timestamp": self.timestamp,
            "table_id": self.table_id,
            "evidence": self.evidence.value,
            "payload": self.payload,
            "mode": self.mode,
            "event_id": self.event_id or self.fingerprint(),
        }
