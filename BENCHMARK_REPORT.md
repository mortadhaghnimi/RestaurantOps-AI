# RestaurantOps — Benchmark Report

**Date:** 2026-12-11  
**Rule:** Measured results only. Synthetic-GT paths are labeled and never cited as detector accuracy.

## Hardware & software (local)

| Item | Value |
|------|-------|
| GPU | NVIDIA GeForce RTX 3050 Ti Laptop GPU (4096 MiB) |
| Driver | 610.91 |
| PyTorch (CUDA env) | **2.6.0+cu124** — `cuda True` |
| Model | YOLOv8n COCO-pretrained (`yolov8n.pt`), `imgsz=416` |
| Env | `.venv-cuda` (isolated from CPU `.venv`) |

Reproduce:

```powershell
.\.venv-cuda\Scripts\Activate.ps1
python scripts/bench_harness.py --frames 100 --device cuda --tag local3050_fp32
python scripts/bench_harness.py --frames 100 --device cuda --fp16 --tag local3050_fp16
python scripts/bench_harness.py --frames 60 --device cpu --tag local_cpu_fp32
python scripts/export_onnx.py --imgsz 416
python scripts/bench_harness.py --frames 80 --device cuda --backend onnx --tag local3050_onnx
python scripts/bench_multistream.py --streams 1,2,4,8 --seconds 12 --yolo --device cuda --fp16
python scripts/gpu_soak.py --minutes 3 --device cuda --fp16
python scripts/plot_benchmarks.py
```

Artifacts: `benchmarks/results/*.json`, `comparison_master.csv`, `multistream_master.csv`, `charts/`.

---

## 1) Detector latency / throughput (actual YOLO)

| Backend | Device | Precision | Wall FPS | inf avg ms | p50 | p95 | p99 |
|---------|--------|-----------|----------|------------|-----|-----|-----|
| PyTorch | CUDA | FP32 | **53.3** | 13.5 | 13.1 | **16.8** | 22.3 |
| PyTorch | CUDA | FP16 | **49.8** | 14.8 | 14.0 | **18.8** | 25.2 |
| PyTorch | CPU | FP32 | **31.5** | 26.2 | 25.2 | **29.7** | 39.4 |
| ONNX (Ultralytics) | CUDA | FP32 | **29.6** | 27.4 | 26.8 | **33.0** | 37.8 |

**Speedup vs CPU baseline (wall FPS):** CUDA FP32 ≈ **1.69×** (53.3 / 31.5).

**Notes**

- FP16 did **not** beat FP32 on YOLOv8n@416 on this 3050 Ti (common for tiny models / overhead).
- ONNX path here uses Ultralytics ONNX runtime wrapper; packaged `onnxruntime` is CPU EP by default unless CUDA EP wheels are installed — treat ONNX as **executed**, optimization TBD on Clipper with ORT-GPU/TensorRT.
- TensorRT engine export: **not successful on this Windows laptop** (run `export_onnx.py --tensorrt` on Clipper Linux).

---

## 2) Concurrent multi-stream (simulated sources + real YOLO)

`simulated_sources=true` — not physical cameras. Queue size=4, workers=1, CUDA FP16.

| Streams | Aggregate FPS | Per-stream FPS | Drops | Errors | inf p95 (ms) |
|---------|---------------|----------------|-------|--------|--------------|
| 1 | **57.5** | 57.5 | 2 | 0 | 22.2 |
| 2 | **39.0** | 19.5 | 22 | 0 | 42.3 |
| 4 | **39.9** | 10.0 | 426 | 0 | 35.7 |
| 8 | **37.1** | 4.6 | 911 | 0 | 37.9 |

**Observation:** On 4 GB VRAM with one worker, aggregate throughput plateaus ~37–40 FPS while **drops rise** beyond 2 streams. Sustainable low-drop operating point ≈ **1–2 streams** on RTX 3050 Ti under this protocol.

---

## 3) Sustained YOLO soak (actual detector)

| Run | Duration | Frames | Errors | FPS | inf p95 |
|-----|----------|--------|--------|-----|---------|
| Local GPU FP16 | **180 s** | 8886 | **0** | **49.3** | **19.8 ms** |
| Clipper ~100 min | **planned** | — | — | — | Run `hpc/clipper/job_bench.sbatch` after inspect |

Claim limit: not 24/7 production certification.

---

## 4) Occupancy evaluation

| Dataset | Precision | Recall | F1 | Caveat |
|---------|-----------|--------|----|--------|
| Synthetic controlled occupancy | 1.0 | 1.0 | 1.0 | GT boxes/footpoints — **not** webcam/YOLO detection accuracy |

COCO person mAP / MOTA / HOTA: **not measured in this pass** (requires labeled download + protocol). Tracking ID-switch rate on MOT: **unavailable**.

---

## 5) Cross-hardware matrix

| Platform | Status |
|----------|--------|
| Local CPU | **Executed** |
| Local RTX 3050 Ti | **Executed** (CUDA) |
| Clipper RTX 8000 | **Scripts ready** — inspect → edit SBATCH → submit |
| Colab GPU | **Notebook ready** — `notebooks/RestaurantOps_Colab_Bench.ipynb` |

---

## Charts

- `benchmarks/results/charts/throughput_comparison.png`
- `benchmarks/results/charts/latency_p95_comparison.png`
- `benchmarks/results/charts/multistream_scalability.png`

---

## MLflow lifecycle (2026-12-12 — executed)

Logged measured JSON benches into Compose MLflow (`http://127.0.0.1:5000`):

| Variant | Source artifact | Role |
|---------|-----------------|------|
| CUDA FP32 | `local3050_fp32_…json` | Best throughput **53.34 FPS** → Production |
| CUDA FP16 | `local3050_fp16_…json` | Compared (no FPS win vs FP32@416) |
| ONNX | `local3050_onnx_…json` | Compared |

Registry: `restaurantops-yolov8n` — evaluate gate (p95≤250ms) → Staging → Production → rollback to prior version → restore Production.  
Evidence file: `benchmarks/results/mlflow_lifecycle.json`.
