"""CLI entrypoint for offline / demo inference runs."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from restaurantops.cv.pipeline import InferencePipeline


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RestaurantOps inference CLI")
    parser.add_argument("--max-frames", type=int, default=60)
    parser.add_argument("--source", choices=["synthetic", "webcam", "file", "rtsp"], default=None)
    parser.add_argument("--path", type=str, default=None)
    parser.add_argument("--no-synthetic-detections", action="store_true")
    parser.add_argument("--out-json", type=str, default=None)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    from restaurantops.config import load_yaml_config

    cfg = load_yaml_config()
    if args.source:
        cfg.setdefault("video", {})["source"] = args.source
    if args.path:
        cfg.setdefault("video", {})["path"] = args.path

    events_out: list[dict] = []

    def on_insight(insight) -> None:
        for ev in insight.events:
            events_out.append(ev.to_dict())
            print(
                f"[{ev.evidence.value}] {ev.event_type} table={ev.table_id} "
                f"t={ev.timestamp:.1f}"
            )

    pipe = InferencePipeline(
        config=cfg,
        use_synthetic_detections=not args.no_synthetic_detections,
        on_insight=on_insight,
    )
    pipe.setup()
    last = None
    for insight in pipe.run(max_frames=args.max_frames):
        last = insight
        if insight.frame_id % 10 == 0:
            print(
                f"frame={insight.frame_id} people={insight.person_count} "
                f"occ={insight.occupancy_pct:.0f}% "
                f"fps={pipe.metrics.last_fps:.1f}"
            )

    summary = pipe.health()
    print(json.dumps(summary, indent=2))
    if last:
        print(
            "tables:",
            {t.table_id: t.status.value for t in last.tables},
        )
    if args.out_json:
        with open(args.out_json, "w", encoding="utf-8") as f:
            json.dump({"events": events_out, "metrics": summary}, f, indent=2)
        print(f"Wrote {args.out_json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
