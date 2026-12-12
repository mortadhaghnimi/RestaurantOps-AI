#!/usr/bin/env python3
"""Sustained YOLO inference soak (actual detector — not synthetic GT).

Default ~100 minutes for Clipper 2h jobs; use --minutes for local shorter runs.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from restaurantops.config import project_root
from restaurantops.cv.detector import PersonDetector
from restaurantops.cv.device import hardware_fingerprint, probe_nvidia_smi
from restaurantops.synthetic.demo_generator import SyntheticVideoSource


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=float, default=100.0)
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--sample-every", type=float, default=60.0)
    parser.add_argument("--out", default="benchmarks/results/gpu_soak.json")
    args = parser.parse_args()

    duration = args.minutes * 60.0
    det = PersonDetector(
        model_path="data/models/yolov8n.pt",
        device=args.device,
        imgsz=args.imgsz,
        half=args.fp16,
    )
    det.warmup(5)
    src = SyntheticVideoSource(fps=30, max_frames=None)

    t0 = time.perf_counter()
    frames = 0
    errors = 0
    latencies: list[float] = []
    samples = []
    last = t0
    rss0 = None
    try:
        import psutil

        rss0 = psutil.Process().memory_info().rss / (1024**2)
    except Exception:  # noqa: BLE001
        pass

    while time.perf_counter() - t0 < duration:
        try:
            image, _, _ = src._render(frames / 30.0)
            batch = det.predict(image)
            latencies.append(batch.inference_ms)
            if len(latencies) > 5000:
                latencies = latencies[-5000:]
            frames += 1
        except Exception:  # noqa: BLE001
            errors += 1
        now = time.perf_counter()
        if now - last >= args.sample_every:
            sample = {
                "t": now - t0,
                "frames": frames,
                "errors": errors,
                "inference_ms_p95": float(np.percentile(latencies, 95)) if latencies else None,
                "nvidia_smi": probe_nvidia_smi(),
            }
            try:
                import psutil

                sample["process_rss_mb"] = psutil.Process().memory_info().rss / (1024**2)
                sample["rss_delta_mb"] = (
                    sample["process_rss_mb"] - rss0 if rss0 is not None else None
                )
            except Exception:  # noqa: BLE001
                pass
            samples.append(sample)
            last = now
            print(json.dumps(sample))

    wall = time.perf_counter() - t0
    result = {
        "duration_seconds": wall,
        "requested_minutes": args.minutes,
        "frames": frames,
        "errors": errors,
        "throughput_fps": frames / wall if wall else None,
        "inference_ms_avg": float(np.mean(latencies)) if latencies else None,
        "inference_ms_p50": float(np.percentile(latencies, 50)) if latencies else None,
        "inference_ms_p95": float(np.percentile(latencies, 95)) if latencies else None,
        "inference_ms_p99": float(np.percentile(latencies, 99)) if latencies else None,
        "device_resolved": det.device,
        "precision": det.precision,
        "imgsz": args.imgsz,
        "fp16": args.fp16,
        "hardware": hardware_fingerprint(),
        "samples": samples,
        "rss0_mb": rss0,
        "claim_limit": "Limited-duration soak — not 24/7 production certification",
        "detector_path": "yolo_actual",
    }
    out = Path(args.out)
    if not out.is_absolute():
        out = project_root() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in result if k != "samples"}, indent=2))


if __name__ == "__main__":
    main()
