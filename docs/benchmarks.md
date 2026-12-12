# Benchmarks

Only measured values. Re-run on your machine before citing numbers.

## Synthetic event pipeline (this workstation)

Command:

```powershell
.\.venv\Scripts\python scripts/benchmark_inference.py --max-frames 80
```

Measured (2026-12-11, synthetic GT detections — **not** YOLO accuracy):

| Metric | Value |
|--------|-------|
| Wall-clock throughput | ~26.7 processed FPS |
| End-to-end p95 | ~7.5 ms |
| Inference (GT path) | ~0.05 ms (placeholder; detector not loaded) |
| Frames processed / skipped | 40 / 40 (`frame_stride=2`) |

Artifact: `benchmarks/results/latest.json`

## Pytest

```powershell
.\.venv\Scripts\pytest -q
```

Result: **11 passed** (unit + integration).

## YOLO / CUDA

Not auto-run in CI (weight download + GPU variance). Locally:

```powershell
.\.venv\Scripts\python scripts/benchmark_inference.py --max-frames 50 --yolo
```

Report CPU/GPU memory from Task Manager / `nvidia-smi` alongside the JSON output. Do not invent figures.
