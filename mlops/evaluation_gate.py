#!/usr/bin/env python3
"""Model promotion evaluation gate (no auto-deploy).

Reads a benchmark JSON artifact and exits non-zero if gates fail.
Intended for CI / manual promote-to-staging workflows.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


DEFAULT_GATES = {
    "max_inference_ms_p95": 250.0,
    "min_processed_fps": 5.0,
}


def evaluate(result: dict, gates: dict) -> list[str]:
    failures: list[str] = []
    metrics = result.get("metrics") or {}
    # Support nested harness format and legacy flat format
    p95 = metrics.get("inference_ms_p95")
    fps = (
        metrics.get("throughput_fps_wall")
        or metrics.get("processed_fps")
        or metrics.get("fps")
        or result.get("throughput_fps_wall")
    )
    path = str(metrics.get("path") or result.get("detector") or result.get("params", {}).get("backend") or "")
    is_yolo = path in {"yolo", "yolo_detector", "pytorch", "onnx"} or "yolo" in path

    if is_yolo and p95 is not None and p95 > gates["max_inference_ms_p95"]:
        failures.append(
            f"inference_ms_p95={p95:.1f} exceeds gate {gates['max_inference_ms_p95']}"
        )
    # Skip FPS gate for pure latency artifacts without throughput
    if fps is not None and fps < gates["min_processed_fps"] and path != "synthetic_gt_pipeline":
        # GT path can be extremely fast; YOLO/ONNX must meet min FPS
        if is_yolo:
            failures.append(f"processed_fps={fps:.2f} below gate {gates['min_processed_fps']}")
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description="RestaurantOps evaluation gate")
    parser.add_argument(
        "--benchmark",
        default="benchmarks/results/latest.json",
        help="Path to benchmark JSON",
    )
    parser.add_argument("--max-inference-ms-p95", type=float, default=250.0)
    parser.add_argument("--min-processed-fps", type=float, default=5.0)
    args = parser.parse_args()

    path = Path(args.benchmark)
    if not path.exists():
        print(f"FAIL: missing benchmark file {path}")
        return 2

    result = json.loads(path.read_text(encoding="utf-8"))
    gates = {
        "max_inference_ms_p95": args.max_inference_ms_p95,
        "min_processed_fps": args.min_processed_fps,
    }
    failures = evaluate(result, gates)
    if failures:
        print("GATE FAILED:")
        for f in failures:
            print(f"  - {f}")
        print("Rollback: keep previous Production MODEL_PATH / registry alias.")
        return 1
    print("GATE PASSED")
    print(json.dumps({"gates": gates, "result_summary": result.get("metrics")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
