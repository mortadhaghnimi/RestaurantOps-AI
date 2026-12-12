"""Authenticated edge→cloud event forwarder with retry, dedupe, offline buffer."""

from __future__ import annotations

import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class CloudEventClient:
    base_url: str
    api_key: str
    buffer_path: str = "data/edge_outbox.jsonl"
    max_buffer: int = 2000
    timeout_s: float = 10.0
    max_retries: int = 3
    _recent_ids: deque[str] = field(default_factory=lambda: deque(maxlen=2000))
    _seen: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.base_url = self.base_url.rstrip("/")
        Path(self.buffer_path).parent.mkdir(parents=True, exist_ok=True)

    def _remember(self, event_id: str) -> bool:
        if event_id in self._seen:
            return False
        if len(self._recent_ids) == self._recent_ids.maxlen:
            old = self._recent_ids[0]
            self._seen.discard(old)
        self._recent_ids.append(event_id)
        self._seen.add(event_id)
        return True

    def enqueue_offline(self, payload: dict[str, Any]) -> None:
        with open(self.buffer_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")

    def flush_offline(self) -> int:
        path = Path(self.buffer_path)
        if not path.exists():
            return 0
        lines = path.read_text(encoding="utf-8").splitlines()
        if not lines:
            return 0
        remaining: list[str] = []
        sent = 0
        for line in lines:
            try:
                payload = json.loads(line)
                if self._post(payload):
                    sent += 1
                else:
                    remaining.append(line)
            except Exception:  # noqa: BLE001
                remaining.append(line)
        path.write_text("\n".join(remaining) + ("\n" if remaining else ""), encoding="utf-8")
        return sent

    def _post(self, payload: dict[str, Any]) -> bool:
        url = f"{self.base_url}/api/v1/ingest/events"
        headers = {"X-API-Key": self.api_key, "Content-Type": "application/json"}
        delay = 0.5
        for attempt in range(1, self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_s) as client:
                    r = client.post(url, headers=headers, json=payload)
                if r.status_code < 300:
                    return True
                logger.warning("ingest HTTP %s: %s", r.status_code, r.text[:200])
            except Exception as exc:  # noqa: BLE001
                logger.warning("ingest attempt %s failed: %s", attempt, exc)
            time.sleep(delay)
            delay *= 2
        return False

    def send_events(self, events: list[dict[str, Any]], occupancy: dict[str, Any] | None = None) -> dict[str, Any]:
        unique = []
        for ev in events:
            eid = str(ev.get("event_id") or ev.get("fingerprint") or f"{ev.get('event_type')}-{ev.get('timestamp')}")
            if self._remember(eid):
                unique.append(ev)
        payload = {
            "sent_at": time.time(),
            "events": unique,
            "occupancy": occupancy,
        }
        if not unique and occupancy is None:
            return {"sent": 0, "buffered": 0}
        ok = self._post(payload)
        if not ok:
            self.enqueue_offline(payload)
            return {"sent": 0, "buffered": 1}
        flushed = self.flush_offline()
        return {"sent": len(unique), "flushed": flushed, "buffered": 0}
