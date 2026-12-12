# RestaurantOps — Architecture

## Edge–cloud split

Video stays on the edge by default. The API/dashboard receive **structured events**, aggregate metrics, and an optional annotated MJPEG preview — not continuous raw CCTV archives.

```
Cameras / files / synthetic replicas   (local edge — CUDA on host)
        │
        ▼
┌─────────────────────────────────────┐
│ Edge inference                      │
│  PersonDetector (PyTorch FP32/FP16  │
│                 or ONNX)            │
│  AnonymousTracker (IoU + coast)     │
│  Zone association (footpoint-first) │
│  Temporal state machines            │
│  Optional MultiStreamEngine         │
│  CloudEventClient (retry/dedupe)    │
└──────────────┬──────────────────────┘
               │ anonymous events + occupancy (HTTPS)
               │ optional local MJPEG preview stays private
               ▼
┌─────────────────────────────────────┐
│ Cloud / Compose API                 │
│  POST /api/v1/ingest/events         │
│  FastAPI + SQLite/Postgres          │
│  React ops console                  │
│  Prometheus / Grafana / MLflow      │
│  Azure Container Apps (gated)       │
└─────────────────────────────────────┘
```

## Single-stream path

`InferencePipeline` (`src/restaurantops/cv/pipeline.py`) owns one source, one detector, one tracker, one event processor, and publishes:

- `latest_insight` → REST occupancy/events
- `latest_jpeg` → `/api/v1/stream/annotated`

## Multi-stream path

`MultiStreamEngine` (`src/restaurantops/cv/multistream.py`):

- N independent trackers + zone state machines
- Shared detector worker(s)
- Bounded per-stream queues with **drop-on-backpressure**
- Explicit `simulated_sources=true` for scalability stress (not physical cameras)

## Zone occupancy

Configured only via YAML (`configs/tables_webcam.yaml`):

- `zone_type`: table | entrance | waiting | service
- `counts_for_occupancy`: dining tables only enter occupancy %

## Evidence model

| Event | Evidence |
|-------|----------|
| occupied / vacant / turnover | observed |
| cleaning_candidate | inferred (never “dirty”) |

## Environments

| Env | Purpose |
|-----|---------|
| `.venv` | CPU-friendly default |
| `.venv-cuda` | Isolated CUDA PyTorch 2.6+cu124 |
| Clipper / Colab | Academic GPU benches (`hpc/`, `notebooks/`) |

## Privacy

Anonymous temporary track IDs, no face recognition, no biometric ID, no employee ranking, raw video not stored by default.
