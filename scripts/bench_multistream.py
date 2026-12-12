#!/usr/bin/env python3
"""Scalability bench: concurrent simulated streams (not physical cameras)."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

from restaurantops.config import project_root
from restaurantops.cv.device import hardware_fingerprint
from restaurantops.cv.multistream import MultiStreamEngine


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--streams",
        default="1,2,4,8",
        help="Comma-separated stream counts",
    )
    parser.add_argument("--seconds", type=float, default=20.0)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--queue-size", type=int, default=4)
    parser.add_argument("--yolo", action="store_true", help="Use real YOLO (slower)")
    parser.add_argument("--device", default="auto")
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--tag", default="multistream")
    parser.add_argument("--out-dir", default="benchmarks/results")
    args = parser.parse_args()

    counts = [int(x) for x in args.streams.split(",") if x.strip()]
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = project_root() / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    hw = hardware_fingerprint()
    rows = []
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for n in counts:
        print(f"=== streams={n} yolo={args.yolo} ===")
        engine = MultiStreamEngine(
            n,
            queue_size=args.queue_size,
            workers=args.workers,
            use_yolo=args.yolo,
            device=args.device,
            half=args.fp16,
            imgsz=args.imgsz,
            simulated_sources=True,
        )
        t0 = time.perf_counter()
        summary = engine.run_for_seconds(args.seconds)
        wall = time.perf_counter() - t0
        agg_fps = summary["frames_processed_total"] / wall if wall else 0.0
        row = {
            "stamp": stamp,
            "num_streams": n,
            "seconds": args.seconds,
            "wall_seconds": wall,
            "use_yolo": args.yolo,
            "device": args.device,
            "fp16": args.fp16,
            "workers": args.workers,
            "queue_size": args.queue_size,
            "frames_processed_total": summary["frames_processed_total"],
            "frames_dropped_total": summary["frames_dropped_total"],
            "errors_total": summary["errors_total"],
            "aggregate_fps": agg_fps,
            "per_stream_fps": agg_fps / n if n else 0.0,
            "inference_ms_p95_all": summary.get("inference_ms_p95_all"),
            "simulated_sources": True,
            "gpu": (hw.get("torch") or {}).get("cuda_device_name"),
        }
        rows.append({"summary": summary, "row": row})
        print(json.dumps(row, indent=2))

    json_path = out_dir / f"{args.tag}_{stamp}.json"
    csv_path = out_dir / "multistream_master.csv"
    json_path.write_text(
        json.dumps({"hardware": hw, "runs": rows}, indent=2),
        encoding="utf-8",
    )
    write_header = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]["row"].keys()))
        if write_header:
            w.writeheader()
        for r in rows:
            w.writerow(r["row"])
    print(f"Wrote {json_path}")


if __name__ == "__main__":
    main()
