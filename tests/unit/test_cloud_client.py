"""Edge→cloud client: dedupe, offline buffer, retry behavior."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from restaurantops.edge.cloud_client import CloudEventClient


def test_dedupe_skips_repeat_event_ids(tmp_path: Path) -> None:
    client = CloudEventClient(
        base_url="http://example.test",
        api_key="k",
        buffer_path=str(tmp_path / "outbox.jsonl"),
    )
    with patch.object(client, "_post", return_value=True) as post:
        r1 = client.send_events([{"event_id": "e1", "event_type": "occupancy"}])
        r2 = client.send_events([{"event_id": "e1", "event_type": "occupancy"}])
    assert r1["sent"] == 1
    assert r2["sent"] == 0
    assert post.call_count == 1


def test_offline_buffer_on_failure(tmp_path: Path) -> None:
    outbox = tmp_path / "outbox.jsonl"
    client = CloudEventClient(base_url="http://example.test", api_key="k", buffer_path=str(outbox))
    with patch.object(client, "_post", return_value=False):
        r = client.send_events([{"event_id": "e2", "event_type": "queue"}])
    assert r["buffered"] == 1
    assert outbox.exists()
    line = json.loads(outbox.read_text(encoding="utf-8").strip())
    assert line["events"][0]["event_id"] == "e2"


def test_flush_offline_after_recovery(tmp_path: Path) -> None:
    outbox = tmp_path / "outbox.jsonl"
    client = CloudEventClient(base_url="http://example.test", api_key="k", buffer_path=str(outbox))
    client.enqueue_offline({"events": [{"event_id": "buffered-1"}], "occupancy": None})
    with patch.object(client, "_post", return_value=True):
        sent = client.flush_offline()
    assert sent == 1
    assert outbox.read_text(encoding="utf-8") == ""


def test_post_retries_then_fails(tmp_path: Path) -> None:
    client = CloudEventClient(
        base_url="http://example.test",
        api_key="secret",
        buffer_path=str(tmp_path / "outbox.jsonl"),
        max_retries=2,
        timeout_s=1.0,
    )
    mock_resp = MagicMock()
    mock_resp.status_code = 503
    mock_resp.text = "busy"
    with patch("httpx.Client") as client_cls:
        inst = client_cls.return_value.__enter__.return_value
        inst.post.return_value = mock_resp
        with patch("time.sleep"):
            ok = client._post({"events": []})
    assert ok is False
    assert inst.post.call_count == 2
