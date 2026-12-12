# RestaurantOps AI

Real-time restaurant operational intelligence: **edge** computer vision → anonymous operational events → manager dashboard and cloud ingest API.

**Privacy-first:** temporary anonymous track IDs, no facial recognition, no biometrics, no employee ranking. Raw video stays on the edge by default.

## Verified capabilities (evidence-backed)

| Capability | Status |
|------------|--------|
| Local CUDA YOLOv8n@416 FP32 (RTX 3050 Ti) | **~53 FPS**, p95 **~17 ms** vs CPU **~32 FPS** (~1.7×) |
| GPU soak | **8,886 frames / 0 errors** (3 min) |
| Multi-stream | Simulated 1–8 streams; low-drop ≈ 1–2 on 4 GB VRAM |
| Docker Compose | API, React, Postgres, MLflow, Prometheus, Grafana — executed locally |
| MLflow lifecycle | Register / promote / rollback from measured benches |
| Kind (local K8s) | Deploy, scale, pod recovery, rollback — executed |
| Azure Container Apps | Live HTTPS slim API (ingest/analytics), scale-to-zero |
| Edge→Azure events | Authenticated ingest verified (`CloudEventClient`) |
| Automated tests | **25 passed** locally |
| CI/CD | GitHub Actions CI + manual OIDC Azure deploy workflow (**configured**; remote run after you publish) |

Do not claim Clipper/Colab/TensorRT wins until those jobs execute. Details: `TECHNICAL_AUDIT.md`, `BENCHMARK_REPORT.md`, `AZURE_DEPLOYMENT.md`.

## Architecture

```text
[Edge laptop — CUDA]
  Webcam / sample video → YOLOv8n → anonymous tracks → zones → events
        │
        │ HTTPS anonymous events only (no raw video)
        ▼
[Azure Container Apps — slim API]
  /api/v1/ingest/events → occupancy / analytics API
```

Local Compose/Kind retain the full stack for development. Cloud keeps **inference on the edge**.

## Quick start — local webcam dashboard

```powershell
cd <repo-root>
copy .env.example .env
.\.venv-cuda\Scripts\Activate.ps1   # see docs/setup-cuda.md
pip install -e ".[dev]"
restaurantops-api

# other terminal
cd dashboard
npm ci
npm run dev
```

Open http://127.0.0.1:5173 → **Start real camera**.

## Docker Compose

```powershell
docker compose up --build -d
# API :8000  Dashboard :8088  MLflow :5000  Prometheus :9091  Grafana :3000
# Optional GPU overlay (host NVIDIA toolkit required):
# docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d
```

## Tests

```powershell
pytest -q
ruff check src tests
```

## Azure

Live API (Canada Central; student region policy):  
`https://restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io`

- Cost controls / cleanup: `COST_REPORT.md`
- Deploy notes: `AZURE_DEPLOYMENT.md`
- **Delete `restoai-rg` when demos finish** to stop ACR Basic charges

## GitHub CI/CD (publish yourself)

Workflows:

- `CI` — tests, lint, frontend build, Docker builds, evaluation gate (on push/PR)
- `Azure Deploy` — **manual only** (`workflow_dispatch` + environment approval); OIDC → ACR → Container Apps → smoke → rollback on failure

Full secrets, OIDC, and exact `git` publish commands: **[docs/github-cicd.md](docs/github-cicd.md)**.

Agents must not commit, push, or trigger remote deploys for you.

## License

Project code: Apache-2.0. Optional Ultralytics YOLO weights/code: AGPL-3.0 (commercial use needs Enterprise or a model swap). See `LICENSE`.
