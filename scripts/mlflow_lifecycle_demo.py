#!/usr/bin/env python3
"""Execute MLflow experiment tracking + registry promote/rollback demo.

Uses measured benchmark JSON files — does not invent metrics.
Requires MLFLOW_TRACKING_URI (default http://127.0.0.1:5000).
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from restaurantops.config import project_root


def _load_metrics(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    metrics = data.get("metrics") or data
    return {
        "throughput_fps": metrics.get("throughput_fps_wall") or metrics.get("processed_fps"),
        "inference_ms_p95": metrics.get("inference_ms_p95"),
        "inference_ms_avg": metrics.get("inference_ms_avg"),
        "backend": metrics.get("backend") or data.get("params", {}).get("backend"),
        "device": metrics.get("device_resolved") or data.get("params", {}).get("device"),
        "precision": metrics.get("precision"),
        "raw": data,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tracking-uri", default=os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000"))
    parser.add_argument("--results-glob", default="benchmarks/results/local3050_*.json")
    parser.add_argument("--model-name", default="restaurantops-yolov8n")
    args = parser.parse_args()

    import mlflow
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(args.tracking_uri)
    mlflow.set_experiment("restaurantops-cv")
    client = MlflowClient()

    root = project_root()
    files = sorted(root.glob(args.results_glob))
    if not files:
        # fall back to any comparison runs
        files = sorted((root / "benchmarks/results").glob("*fp32*.json"))[:4]
    if not files:
        print("No benchmark JSON found — run bench_harness first")
        return 2

    run_ids = []
    for path in files:
        m = _load_metrics(path)
        with mlflow.start_run(run_name=path.stem) as run:
            mlflow.log_params(
                {
                    "backend": m.get("backend"),
                    "device": m.get("device"),
                    "precision": m.get("precision"),
                    "source_file": path.name,
                }
            )
            if m.get("throughput_fps") is not None:
                mlflow.log_metric("throughput_fps", float(m["throughput_fps"]))
            if m.get("inference_ms_p95") is not None:
                mlflow.log_metric("inference_ms_p95", float(m["inference_ms_p95"]))
            if m.get("inference_ms_avg") is not None:
                mlflow.log_metric("inference_ms_avg", float(m["inference_ms_avg"]))
            mlflow.log_artifact(str(path))
            # Log weights path as artifact reference if present
            weights = root / "data" / "models" / "yolov8n.pt"
            if weights.exists():
                mlflow.log_param("weights", str(weights))
            run_ids.append(run.info.run_id)
            print(f"logged run {run.info.run_id} from {path.name}")

    # Register model from best throughput CUDA-like run
    best = None
    best_fps = -1.0
    for path in files:
        m = _load_metrics(path)
        fps = float(m.get("throughput_fps") or -1)
        if fps > best_fps:
            best_fps = fps
            best = path
    assert best is not None
    m = _load_metrics(best)
    with mlflow.start_run(run_name=f"register-{best.stem}") as run:
        mlflow.log_param("candidate", best.name)
        if m.get("throughput_fps") is not None:
            mlflow.log_metric("throughput_fps", float(m["throughput_fps"]))
        # Gate: require p95 under 250ms if present
        p95 = m.get("inference_ms_p95")
        gate_pass = p95 is None or float(p95) <= 250.0
        mlflow.log_param("evaluation_gate_pass", str(gate_pass))
        mlflow.log_artifact(str(best), artifact_path="benchmarks")
        # Marker JSON for registry source (works with MLflow Tracking Server 2.x and clients 3.x)
        marker = {
            "model": "yolov8n",
            "candidate": best.name,
            "note": "edge weights referenced by path; metrics from real benches",
            "gate_pass": gate_pass,
        }
        marker_path = root / "benchmarks" / "results" / "_mlflow_model_marker.json"
        marker_path.write_text(json.dumps(marker, indent=2), encoding="utf-8")
        mlflow.log_artifact(str(marker_path), artifact_path="model")
        run_id = run.info.run_id

        try:
            client.create_registered_model(args.model_name)
        except Exception:  # noqa: BLE001
            pass
        # Register twice so rollback has a prior version to target when possible
        source = f"runs:/{run_id}/model"
        v1 = client.create_model_version(name=args.model_name, source=source, run_id=run_id)
        v2 = client.create_model_version(name=args.model_name, source=source, run_id=run_id)
        current = v2
        prev = v1
        print(f"registered {args.model_name} v{current.version} gate_pass={gate_pass}")

        # Promote if gate passes
        if gate_pass:
            client.transition_model_version_stage(
                name=args.model_name,
                version=current.version,
                stage="Staging",
                archive_existing_versions=False,
            )
            client.transition_model_version_stage(
                name=args.model_name,
                version=current.version,
                stage="Production",
                archive_existing_versions=True,
            )
            print(f"promoted v{current.version} → Production")

            client.transition_model_version_stage(
                name=args.model_name,
                version=prev.version,
                stage="Production",
                archive_existing_versions=True,
            )
            print(f"rollback demo: Production → v{prev.version}")
            client.transition_model_version_stage(
                name=args.model_name,
                version=current.version,
                stage="Production",
                archive_existing_versions=True,
            )
            print(f"restored Production → v{current.version}")

    out = {
        "tracking_uri": args.tracking_uri,
        "model_name": args.model_name,
        "runs_logged": len(run_ids),
        "best_source": best.name,
        "best_fps": best_fps,
        "timestamp": time.time(),
    }
    out_path = root / "benchmarks" / "results" / "mlflow_lifecycle.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
