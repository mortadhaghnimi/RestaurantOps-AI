#!/usr/bin/env python3
"""Occupancy F1 on a small reproducible synthetic-labeled set.

Labels are derived from the synthetic scene generator's known agent→table mapping
and verified by the association rules — this measures occupancy pipeline
correctness on controlled data, NOT real CCTV detection accuracy.

Person detection mAP on COCO is a separate optional script (requires download).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from restaurantops.config import load_tables_config, project_root
from restaurantops.cv.rois import assign_tracks_to_zones, load_table_rois
from restaurantops.events.processor import EventProcessor
from restaurantops.synthetic.demo_generator import SyntheticVideoSource


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--out", default="benchmarks/results/occupancy_eval_synthetic.json")
    args = parser.parse_args()

    src = SyntheticVideoSource(fps=20, max_frames=args.frames, seed=7)
    tables_cfg = load_tables_config()
    rois = load_table_rois(tables_cfg, src.width, src.height)
    table_rois = [r for r in rois if r.counts_for_occupancy]
    proc = EventProcessor(
        rois=rois,
        occupied_confirm_frames=1,
        vacant_confirm_frames=1,
        mode="simulated",
    )

    # Evaluate table occupancy classification vs GT derived from agent footpoints
    tp = fp = fn = tn = 0
    for i in range(args.frames):
        image, xyxy, conf = src._render(i / 20.0)
        tids = np.arange(1, len(xyxy) + 1, dtype=np.int32)
        insight = proc.process(float(i), i, xyxy, tids)

        # GT: table occupied if any GT footpoint associates to it
        gt_assoc = assign_tracks_to_zones(xyxy, tids, table_rois, 0.12)
        for roi in table_rois:
            gt_occ = len(gt_assoc.get(roi.id, [])) > 0
            pred = next(s for s in insight.tables if s.table_id == roi.id)
            pred_occ = pred.status.value == "occupied"
            if gt_occ and pred_occ:
                tp += 1
            elif not gt_occ and pred_occ:
                fp += 1
            elif gt_occ and not pred_occ:
                fn += 1
            else:
                tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    result = {
        "dataset": "synthetic_controlled_occupancy",
        "frames": args.frames,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "caveat": (
            "Uses synthetic GT boxes/footpoints — NOT webcam/YOLO detection accuracy. "
            "Do not cite as real CCTV mAP."
        ),
    }
    out = Path(args.out)
    if not out.is_absolute():
        out = project_root() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
