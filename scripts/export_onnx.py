#!/usr/bin/env python3
"""Export YOLOv8n to ONNX (and optionally TensorRT engine on Linux)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from restaurantops.config import project_root


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", default="data/models/yolov8n.pt")
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--tensorrt", action="store_true", help="Try TensorRT export (Linux+TRT)")
    parser.add_argument("--out-json", default="benchmarks/results/export_meta.json")
    args = parser.parse_args()

    from ultralytics import YOLO

    weights = Path(args.weights)
    if not weights.is_absolute():
        weights = project_root() / weights
    if not weights.exists():
        model = YOLO("yolov8n.pt")
    else:
        model = YOLO(str(weights))

    meta: dict = {"weights": str(weights), "imgsz": args.imgsz}
    onnx_path = model.export(format="onnx", imgsz=args.imgsz, simplify=True)
    meta["onnx"] = str(onnx_path)
    # Copy next to project models if exported elsewhere
    dest = project_root() / "data" / "models" / "yolov8n.onnx"
    try:
        import shutil

        shutil.copy(onnx_path, dest)
        meta["onnx_project"] = str(dest)
    except Exception as exc:  # noqa: BLE001
        meta["onnx_copy_error"] = str(exc)

    if args.tensorrt:
        try:
            engine = model.export(format="engine", imgsz=args.imgsz, half=True)
            meta["tensorrt"] = str(engine)
        except Exception as exc:  # noqa: BLE001
            meta["tensorrt_error"] = str(exc)
            meta["tensorrt"] = None

    out = Path(args.out_json)
    if not out.is_absolute():
        out = project_root() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
