#!/usr/bin/env python3
"""Portable cross-hardware benchmark harness.

Fair protocol:
- identical weights / imgsz / warmup
- separate synthetic-GT vs real YOLO detector paths
- JSON + CSV artifacts with hardware fingerprint
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

import numpy as np

from restaurantops.config import load_yaml_config, project_root
from restaurantops.cv.detector import PersonDetector
from restaurantops.cv.device import hardware_fingerprint
from restaurantops.cv.pipeline import InferencePipeline
from restaurantops.cv.video_source import FramePacket
from restaurantops.synthetic.demo_generator import SyntheticVideoSource


def _pct(xs: list[float], p: float) -> float | None:
    if not xs:
        return None
    return float(np.percentile(np.asarray(xs, dtype=np.float64), p))


def _try_mlflow(result: dict) -> None:
    try:
        import mlflow

        mlflow.set_experiment("restaurantops-cv")
        with mlflow.start_run(run_name=result.get("run_name", "bench")):
            for k, v in (result.get("params") or {}).items():
                mlflow.log_param(k, v)
            metrics = result.get("metrics") or {}
            for k, v in metrics.items():
                if isinstance(v, (int, float)) and v is not None:
                    mlflow.log_metric(k, float(v))
            out = result.get("artifact_path")
            if out:
                mlflow.log_artifact(out)
    except Exception as exc:  # noqa: BLE001
        result["mlflow_error"] = str(exc)


def bench_detector(
    *,
    frames: int,
    imgsz: int,
    device: str,
    half: bool,
    backend: str,
    warmup: int,
) -> dict:
    src = SyntheticVideoSource(fps=30, max_frames=frames)
    det = PersonDetector(
        model_path="data/models/yolov8n.pt",
        device=device,
        imgsz=imgsz,
        half=half,
        backend=backend if backend in {"pytorch", "onnx"} else "pytorch",
        onnx_path="data/models/yolov8n.onnx" if backend == "onnx" else None,
    )
    det.warmup(warmup)
    latencies: list[float] = []
    t0 = time.perf_counter()
    for i in range(frames):
        image, _, _ = src._render(i / 30.0)
        batch = det.predict(image)
        latencies.append(batch.inference_ms)
    wall = time.perf_counter() - t0
    return {
        "path": "yolo_detector",
        "backend": backend,
        "device_resolved": det.device,
        "precision": det.precision,
        "imgsz": imgsz,
        "frames": frames,
        "warmup": warmup,
        "wall_seconds": wall,
        "throughput_fps_wall": frames / wall if wall else None,
        "inference_ms_avg": float(np.mean(latencies)),
        "inference_ms_p50": _pct(latencies, 50),
        "inference_ms_p95": _pct(latencies, 95),
        "inference_ms_p99": _pct(latencies, 99),
        "latencies_ms": latencies,
    }


def bench_pipeline_gt(frames: int) -> dict:
    src = SyntheticVideoSource(fps=30, max_frames=frames)
    pipe = InferencePipeline(source=src, use_synthetic_detections=True)
    pipe.setup()
    t0 = time.perf_counter()
    n = 0
    for i in range(frames):
        image, xyxy, conf = src._render(i / 30.0)
        src._gt_boxes = [xyxy, conf]
        packet = FramePacket(
            frame_id=i,
            timestamp=time.time(),
            image_bgr=image,
            source="synthetic",
            width=src.width,
            height=src.height,
            gt_xyxy=xyxy,
            gt_confidence=conf,
        )
        if pipe.process_frame(packet):
            n += 1
    wall = time.perf_counter() - t0
    return {
        "path": "synthetic_gt_pipeline",
        "frames": frames,
        "insights": n,
        "wall_seconds": wall,
        "throughput_fps_wall": n / wall if wall else None,
        "metrics": pipe.metrics.summary(),
        "note": "NOT detector accuracy — GT boxes bypass YOLO",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=80)
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--backend", choices=["pytorch", "onnx", "gt"], default="pytorch")
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--mlflow", action="store_true")
    parser.add_argument("--tag", default="local")
    parser.add_argument("--out-dir", default="benchmarks/results")
    args = parser.parse_args()

    hw = hardware_fingerprint()
    if args.backend == "gt":
        metrics = bench_pipeline_gt(args.frames)
    else:
        metrics = bench_detector(
            frames=args.frames,
            imgsz=args.imgsz,
            device=args.device,
            half=args.fp16,
            backend=args.backend,
            warmup=args.warmup,
        )

    stamp = time.strftime("%Y%m%d_%H%M%S")
    run_name = f"{args.tag}_{args.backend}_{'fp16' if args.fp16 else 'fp32'}_{stamp}"
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = project_root() / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{run_name}.json"
    csv_path = out_dir / f"{run_name}.csv"

    result = {
        "run_name": run_name,
        "timestamp": time.time(),
        "params": {
            "frames": args.frames,
            "imgsz": args.imgsz,
            "device": args.device,
            "fp16": args.fp16,
            "backend": args.backend,
            "warmup": args.warmup,
            "tag": args.tag,
        },
        "hardware": hw,
        "metrics": {k: v for k, v in metrics.items() if k != "latencies_ms"},
        "raw": metrics,
        "artifact_path": str(json_path),
    }
    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    # CSV summary row
    row = {
        "run_name": run_name,
        "backend": args.backend,
        "fp16": args.fp16,
        "imgsz": args.imgsz,
        "device": metrics.get("device_resolved", args.device),
        "torch": (hw.get("torch") or {}).get("torch_version"),
        "cuda": (hw.get("torch") or {}).get("cuda_available"),
        "gpu": (hw.get("torch") or {}).get("cuda_device_name"),
        "throughput_fps_wall": metrics.get("throughput_fps_wall"),
        "inference_ms_avg": metrics.get("inference_ms_avg"),
        "inference_ms_p50": metrics.get("inference_ms_p50"),
        "inference_ms_p95": metrics.get("inference_ms_p95"),
        "inference_ms_p99": metrics.get("inference_ms_p99"),
    }
    write_header = not csv_path.exists()
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        w.writeheader()
        w.writerow(row)

    # Append to master comparison CSV
    master = out_dir / "comparison_master.csv"
    write_header = not master.exists()
    with master.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row.keys()))
        if write_header:
            w.writeheader()
        w.writerow(row)

    if args.mlflow:
        _try_mlflow(result)

    # Also refresh latest pointer for gates
    latest = out_dir / "latest.json"
    latest.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("run_name", "params", "hardware", "metrics")}, indent=2))


if __name__ == "__main__":
    main()
