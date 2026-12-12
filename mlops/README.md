# MLOps workflow

## Goals

- Track experiments (latency, FPS, occupancy accuracy) in MLflow.
- Version detector weights in a model registry.
- Promote models only after evaluation gates pass.
- Support rollback to the previous registry stage.

## Safety rules

1. **No auto-deploy of retrained weights** to production without a human-approved gate.
2. Synthetic-demo metrics are labeled `mode=simulated` and must not be mixed with live accuracy claims.
3. The project is AGPL-3.0; network use and distribution require AGPL compliance (see root `LICENSE` / `NOTICE`).

## Suggested stages

`None` → `Staging` → `Production`

## Evaluation gates (minimum)

| Metric | Gate | Notes |
|--------|------|-------|
| Inference p95 latency | < configured budget (e.g. 200 ms @ imgsz 640 on target HW) | Measured, not estimated |
| FPS sustained | ≥ operational target with frame_stride | Include tracking + events |
| Occupancy F1 on labeled clips | ≥ baseline of current Production model | Requires labeled data |
| Smoke test | API health + synthetic pipeline | CI must pass |

## Commands

```bash
# optional profile
docker compose --profile mlops up -d mlflow

# log a local benchmark run
python scripts/benchmark_inference.py --max-frames 100 --log-mlflow
```

Rollback: re-point `MODEL_PATH` / registry alias to the previous Production version and restart the edge worker.
