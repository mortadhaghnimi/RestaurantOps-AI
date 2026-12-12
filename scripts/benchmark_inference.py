#!/usr/bin/env python3
"""Reproducible local benchmarks. Never fabricates results."""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import time
from pathlib import Path

import numpy as np

from restaurantops.config import project_root
from restaurantops.cv.pipeline import InferencePipeline
from restaurantops.cv.video_source import FramePacket
from restaurantops.synthetic.demo_generator import SyntheticVideoSource


def _nvidia_smi() -> dict | None:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        name, util, mem_used, mem_total = [x.strip() for x in out.split(",")]
        return {
            "name": name,
            "gpu_util_pct": float(util),
            "vram_used_mb": float(mem_used),
            "vram_total_mb": float(mem_total),
        }
    except Exception:  # noqa: BLE001
        return None


def _cpu_ram() -> dict:
    info: dict = {"platform": platform.platform(), "processor": platform.processor()}
    try:
        import psutil

        info["cpu_percent"] = psutil.cpu_percent(interval=0.2)
        info["ram_used_mb"] = psutil.virtual_memory().used / (1024**2)
        info["ram_total_mb"] = psutil.virtual_memory().total / (1024**2)
        info["process_rss_mb"] = psutil.Process(os.getpid()).memory_info().rss / (1024**2)
    except Exception as exc:  # noqa: BLE001
        info["psutil_error"] = str(exc)
    return info


def _api_latency(n: int = 20) -> dict | None:
    try:
        from fastapi.testclient import TestClient
        from restaurantops.api.main import create_app
        from restaurantops.config.settings import get_settings

        get_settings.cache_clear()
        os.environ["SYNTHETIC_DEMO"] = "false"
        os.environ["DEFAULT_VIDEO_SOURCE"] = "none"
        # Avoid auto-start webcam during bench
        import restaurantops.api.main as main_mod

        app = create_app()
        # Override lifespan auto-start by not using lifespan context heavily
        times = []
        with TestClient(app, raise_server_exceptions=False) as c:
            for _ in range(n):
                t0 = time.perf_counter()
                r = c.get("/api/v1/health")
                times.append((time.perf_counter() - t0) * 1000)
                if r.status_code >= 500:
                    return {"error": r.text}
        arr = np.asarray(times, dtype=np.float64)
        return {
            "n": n,
            "avg_ms": float(arr.mean()),
            "p95_ms": float(np.percentile(arr, 95)),
            "endpoint": "/api/v1/health",
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def run_pipeline_bench(max_frames: int, yolo: bool, device: str | None) -> dict:
    src = SyntheticVideoSource(fps=30, max_frames=max_frames)
    cfg = None
    if device:
        from restaurantops.config import load_yaml_config

        cfg = load_yaml_config()
        cfg.setdefault("inference", {})["device"] = device
        cfg.setdefault("video", {})["source"] = "synthetic"
    pipe = InferencePipeline(
        config=cfg,
        source=src,
        use_synthetic_detections=not yolo,
    )
    pipe.setup()
    t0 = time.perf_counter()
    insights = 0
    for i in range(max_frames):
        t = i / 30.0
        image, xyxy, conf = src._render(t)
        packet = FramePacket(
            frame_id=i,
            timestamp=time.time(),
            image_bgr=image,
            source="synthetic",
            width=src.width,
            height=src.height,
        )
        src._gt_boxes = [xyxy, conf]
        if pipe.process_frame(packet):
            insights += 1
    wall = time.perf_counter() - t0
    summary = pipe.metrics.summary()
    return {
        "timestamp": time.time(),
        "mode": "simulated",
        "detector": "yolo" if yolo else "synthetic_gt",
        "device_requested": device or "auto",
        "imgsz": (cfg or {}).get("inference", {}).get("imgsz") if cfg else 416,
        "max_frames": max_frames,
        "insights": insights,
        "wall_seconds": wall,
        "throughput_fps_wall": insights / wall if wall > 0 else None,
        "metrics": summary,
        "system": _cpu_ram(),
        "gpu": _nvidia_smi(),
        "note": (
            "Synthetic GT detections measure event/tracking throughput, not detector accuracy. "
            "Use --yolo for YOLO latency on synthetic frames (no person-accuracy claim)."
        ),
        "unavailable": {
            "tracking_id_switches": "No annotated MOT sequence in repo",
            "occupancy_precision_recall": "No labeled occupancy dataset in repo",
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-frames", type=int, default=100)
    parser.add_argument("--yolo", action="store_true")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default=None)
    parser.add_argument("--api-latency", action="store_true")
    parser.add_argument("--out", type=str, default="benchmarks/results/latest.json")
    args = parser.parse_args()

    result = run_pipeline_bench(args.max_frames, args.yolo, args.device)
    if args.api_latency:
        result["api_latency"] = _api_latency()

    out = Path(args.out)
    if not out.is_absolute():
        out = project_root() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
