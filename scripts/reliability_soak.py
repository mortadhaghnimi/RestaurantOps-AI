#!/usr/bin/env python3
"""Sustained local reliability soak (default 10 minutes).

Measures frames processed, errors, and FPS stability. Does not claim 24/7 production readiness.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from restaurantops.config import load_yaml_config, project_root
from restaurantops.cv.pipeline import InferencePipeline
from restaurantops.cv.video_source import FramePacket
from restaurantops.synthetic.demo_generator import SyntheticVideoSource


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--yolo", action="store_true")
    parser.add_argument("--out", default="benchmarks/results/soak.json")
    args = parser.parse_args()

    duration = max(1.0, args.minutes * 60.0)
    src = SyntheticVideoSource(fps=15, max_frames=None)
    cfg = load_yaml_config()
    cfg.setdefault("video", {})["source"] = "synthetic"
    pipe = InferencePipeline(
        config=cfg,
        source=src,
        use_synthetic_detections=not args.yolo,
    )
    pipe.setup()

    t0 = time.perf_counter()
    errors = 0
    frame_i = 0
    samples = []
    last_sample = t0
    try:
        while time.perf_counter() - t0 < duration:
            t = frame_i / 15.0
            try:
                image, xyxy, conf = src._render(t)
                packet = FramePacket(
                    frame_id=frame_i,
                    timestamp=time.time(),
                    image_bgr=image,
                    source="synthetic",
                    width=src.width,
                    height=src.height,
                )
                src._gt_boxes = [xyxy, conf]
                pipe.process_frame(packet)
            except Exception:  # noqa: BLE001
                errors += 1
            frame_i += 1
            now = time.perf_counter()
            if now - last_sample >= 30.0:
                samples.append(
                    {
                        "t": now - t0,
                        "metrics": pipe.metrics.summary(),
                        "errors": errors,
                    }
                )
                last_sample = now
    finally:
        pipe.stop()

    wall = time.perf_counter() - t0
    result = {
        "duration_seconds": wall,
        "requested_minutes": args.minutes,
        "frames": frame_i,
        "errors": errors,
        "final_metrics": pipe.metrics.summary(),
        "samples_every_30s": samples,
        "detector": "yolo" if args.yolo else "synthetic_gt",
        "claim_limit": "Local soak only — not a 24/7 production reliability certificate",
    }
    out = Path(args.out)
    if not out.is_absolute():
        out = project_root() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
