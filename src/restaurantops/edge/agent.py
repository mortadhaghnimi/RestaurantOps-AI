"""Local edge agent: webcam/CUDA inference → authenticated cloud ingest."""

from __future__ import annotations

import argparse
import logging
import os
import time

from restaurantops.config import load_yaml_config
from restaurantops.cv.pipeline import InferencePipeline
from restaurantops.edge.cloud_client import CloudEventClient

logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="RestaurantOps edge→cloud agent")
    parser.add_argument("--cloud-url", default=os.getenv("CLOUD_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--api-key", default=os.getenv("API_KEY", "dev-api-key-change-me"))
    parser.add_argument("--source", default="webcam", choices=["webcam", "synthetic", "file"])
    parser.add_argument("--device", default=os.getenv("INFERENCE_DEVICE", "auto"))
    parser.add_argument("--max-frames", type=int, default=None)
    parser.add_argument("--occupancy-every", type=float, default=2.0)
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_yaml_config()
    cfg.setdefault("video", {})["source"] = args.source
    cfg.setdefault("inference", {})["device"] = args.device

    client = CloudEventClient(base_url=args.cloud_url, api_key=args.api_key)
    last_occ = 0.0

    def on_insight(insight) -> None:
        nonlocal last_occ
        events = [e.to_dict() for e in insight.events]
        occ_payload = None
        now = time.time()
        if now - last_occ >= args.occupancy_every:
            last_occ = now
            occ_payload = {
                "timestamp": insight.timestamp,
                "mode": insight.mode,
                "person_count": insight.person_count,
                "occupied_tables": insight.occupied_tables,
                "vacant_tables": insight.vacant_tables,
                "cleaning_candidates": insight.cleaning_candidates,
                "occupancy_pct": insight.occupancy_pct,
                "table_count": insight.table_count,
                "tables": [t.to_dict() for t in insight.tables],
            }
        if events or occ_payload:
            result = client.send_events(events, occ_payload)
            logger.info("forwarded %s", result)

    pipe = InferencePipeline(
        config=cfg,
        use_synthetic_detections=(args.source == "synthetic"),
        on_insight=on_insight,
    )
    pipe.setup()
    logger.info("Edge agent started → %s source=%s device=%s", args.cloud_url, args.source, args.device)
    for _ in pipe.run(max_frames=args.max_frames):
        pass
    client.flush_offline()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
