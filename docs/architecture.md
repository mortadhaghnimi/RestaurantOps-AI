# Architecture

## Edge–cloud split

```
Camera / file / webcam / synthetic
        │
        ▼
┌───────────────────────┐
│ Edge inference host   │  (Windows laptop / future Jetson)
│  YOLO person detect   │
│  Anonymous IoU track  │
│  Table ROI association│
│  Temporal state machines
└───────────┬───────────┘
            │ structured events + aggregate metrics only
            ▼
┌───────────────────────┐
│ FastAPI + DB          │
│ Manager dashboard     │
│ Prometheus / Grafana  │
│ Optional MLflow       │
└───────────────────────┘
```

Raw video stays on the edge by default (`STORE_RAW_VIDEO=false`).

## Observable vs inferred

| Signal | Level | Basis |
|--------|-------|-------|
| Person detection | observed | Detector output |
| Anonymous track ID | observed | Tracker (ephemeral) |
| Table occupied / vacant | observed | ROI association + hysteresis |
| Turnover / dwell time | observed | Time between confirmed occupy→vacant |
| Cleaning candidate | **inferred** | Vacancy after a guest dwell; does **not** prove dirty |
| Customer served | **not claimed** | No waiter/dish evidence in MVP |
| Employee ranking | **out of scope** | Aggregate ops only |

## Model choice (trade-offs)

| Option | Pros | Cons |
|--------|------|------|
| **YOLOv8n (Ultralytics)** — default | Strong accuracy/speed, easy ops, nano fits 4 GB VRAM | **AGPL-3.0** — commercial use needs Enterprise license or replacement |
| YOLOX / other Apache-2.0 detectors | Permissive license | More integration work |
| ONNX Runtime | Portable CPU/GPU, smaller deploy deps | Export + validation step |

**Decision:** Ship YOLOv8n for the portfolio MVP with an explicit license caveat; keep detector behind `PersonDetector` so weights can be swapped. See root `LICENSE` + `NOTICE` for Apache-2.0 / AGPL-3.0 attribution and source-availability expectations.

## VRAM strategy (RTX 3050 Ti 4 GB)

- Nano weights (`yolov8n.pt`)
- `imgsz=640` (drop to 416 under pressure)
- `frame_stride≥2`
- `torch.cuda.set_per_process_memory_fraction(0.7)`
- Synthetic GT path for event-engine demos without loading YOLO

## Modular packages

- `restaurantops.cv` — sources, detect, track, ROI, pipeline
- `restaurantops.events` — state machines + evidence tagging
- `restaurantops.api` — FastAPI + auth + runtime thread
- `restaurantops.db` — SQLAlchemy models (SQLite local / Postgres Compose)
- `restaurantops.synthetic` — consent-free demo scene
- `restaurantops.metrics` — Prometheus

## Future demand forecasting

Not in MVP. Planned as a separate batch job on occupancy snapshots (Prophet/sktime), never coupled to the real-time hot path.
