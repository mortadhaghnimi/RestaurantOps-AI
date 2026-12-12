# RestaurantOps AI

**Real-time restaurant operations intelligence with edge computer vision, measurable GPU performance, and a verified cloud delivery pipeline.**

[![CI](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/workflows/ci.yml)
[![Azure Deploy](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/workflows/azure-deploy.yml/badge.svg?branch=main)](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/workflows/azure-deploy.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![CUDA](https://img.shields.io/badge/CUDA-edge%20inference-76B900)
[![License](https://img.shields.io/badge/project%20code-Apache--2.0-blue.svg)](LICENSE)
[![YOLO notice](https://img.shields.io/badge/Detector-Ultralytics_AGPL--3.0-orange.svg)](NOTICE)

RestaurantOps AI turns camera observations into structured operational signals: table occupancy, zone activity, turnover events and cleaning candidates. It is an engineering prototype that connects real-time perception to a manager-facing dashboard and an authenticated cloud analytics API, without sending raw video to the cloud by default.

Built by [Mortadha Ghnimi](https://mortadhaghnimi.github.io/).

## Live dining dashboard

![RestaurantOps AI — illustrative dining dashboard](RestaurantOps%20AI%20Live%20Dining%20Dashboard.png)

*Illustrative, AI-generated product visualization of the dining-area monitoring workflow. Camera imagery, occupancy values, tracking overlays and live events are simulated for presentation; this is not a captured inference run. The implemented tracker uses anonymous IoU association, not DeepSORT. See the measured benchmarks below for actual performance.*

## Results at a glance

| Measured result | Value |
|---|---:|
| YOLOv8n CUDA FP32 throughput (RTX 3050 Ti Laptop, 4 GB VRAM) | **53.3 FPS** |
| Detector inference p95 latency | **16.8 ms** |
| CPU baseline throughput | 31.5 FPS |
| GPU vs CPU throughput | **1.69×** |
| GPU FP16 soak test (3 minutes) | **8,886 frames / 0 errors** |
| GitHub CI #5 | **36 passed, 1 skipped; 73% coverage** |
| Azure Deploy #2 | **Successful — intended revision, health and authenticated ingest verified** |

Results are from the recorded local benchmark protocol and GitHub workflow runs, not claims about performance in a deployed restaurant. See [benchmark report](BENCHMARK_REPORT.md), [CI run](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/runs/48956020174) and [CD run](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/runs/48956495510).

## Contents

- [Live dining dashboard](#live-dining-dashboard)
- [What the system does](#what-the-system-does)
- [Architecture](#architecture)
- [Performance and evaluation](#performance-and-evaluation)
- [MLOps and delivery](#mlops-and-delivery)
- [Quick start](#quick-start)
- [Repository guide](#repository-guide)
- [Privacy, security and cost](#privacy-security-and-cost)
- [Limitations and next steps](#limitations-and-next-steps)
- [License](#license)

## What the system does

- **Edge perception:** real webcam or video input, YOLOv8n person detection, anonymous temporary tracking and configurable spatial zones.
- **Operational events:** table occupied/vacant transitions, turnover events and inferred cleaning candidates (not verified cleanliness).
- **Manager dashboard:** React interface backed by FastAPI occupancy and event analytics, with an optional local annotated video preview.
- **Multi-stream execution:** independent per-stream trackers and state machines, shared detector workers and bounded queues with explicit frame dropping under backpressure.
- **Edge-to-cloud integration:** authenticated structured event delivery with retry/deduplication, while inference remains local.
- **Engineering lifecycle:** repeatable benchmarks, evaluation gates, MLflow registry operations, automated tests, container builds, observability and Azure deployment.

## Architecture

```mermaid
flowchart LR
    subgraph EDGE["Edge runtime — laptop / CUDA"]
        A["Camera / file / synthetic source"] --> B["YOLOv8n detector"]
        B --> C["Anonymous IoU tracker"]
        C --> D["Zone association + state machines"]
        D --> E["Operational events"]
        E --> F["CloudEventClient"]
    end
    subgraph LOCAL["Local development stack"]
        E --> G["FastAPI"]
        G --> H["SQLite / PostgreSQL"]
        G --> I["React dashboard"]
        G --> J["Prometheus / Grafana"]
        K["Benchmark artifacts"] --> L["Evaluation gate / MLflow"]
    end
    subgraph CLOUD["Azure Container Apps — slim API"]
        F -->|"Authenticated HTTPS events"| M["Ingest / analytics API"]
        M --> N["Cloud event storage"]
    end
```

The cloud image is intentionally slim: it does **not** host the GPU detector, continuous video or the entire local observability stack. Local Docker Compose and Kind deployments demonstrate the fuller system. See [architecture notes](ARCHITECTURE.md).

### Technology choices

| Layer | Stack |
|---|---|
| Vision and inference | Python, PyTorch, YOLOv8n, OpenCV, CUDA, ONNX |
| API and data | FastAPI, Pydantic, SQLAlchemy, SQLite, PostgreSQL |
| Web application | React, TypeScript, Vite, Recharts |
| Model lifecycle | MLflow, benchmark harnesses, evaluation gates |
| Containers and infrastructure | Docker, Docker Compose, Kubernetes (Kind), Terraform, Azure Container Apps, ACR |
| Delivery and observability | GitHub Actions, OIDC, pytest, Ruff, Trivy, Prometheus, Grafana |

## Performance and evaluation

### Detector benchmarks

Recorded using COCO-pretrained YOLOv8n at image size 416 on a laptop with NVIDIA RTX 3050 Ti (4 GB VRAM), using PyTorch 2.6.0+cu124 for the CUDA path.

| Backend | Device / precision | Wall FPS ↑ | Inference p95 ↓ |
|---|---|---:|---:|
| PyTorch | CUDA FP32 | **53.3** | **16.8 ms** |
| PyTorch | CUDA FP16 | 49.8 | 18.8 ms |
| PyTorch | CPU FP32 | 31.5 | 29.7 ms |
| ONNX via Ultralytics | FP32, CUDA requested* | 29.6 | 33.0 ms |

*The ONNX execution provider was not independently verified as CUDA. Do not interpret this row as a validated ONNX GPU speedup. FP16 was slower than FP32 in this particular small-model benchmark.

<p align="center">
  <img src="benchmarks/results/charts/throughput_comparison.png" width="48%" alt="Recorded detector throughput comparison">
  <img src="benchmarks/results/charts/latency_p95_comparison.png" width="48%" alt="Recorded detector p95 inference latency comparison">
</p>

### Concurrent streams and reliability

Real YOLO inference with **simulated sources**, one detector worker and bounded queues of size four:

| Streams | Aggregate FPS | FPS per stream | Dropped frames | Errors |
|---:|---:|---:|---:|---:|
| 1 | 57.5 | 57.5 | 2 | 0 |
| 2 | 39.0 | 19.5 | 22 | 0 |
| 4 | 39.9 | 10.0 | 426 | 0 |
| 8 | 37.1 | 4.6 | 911 | 0 |

<p align="center"><img src="benchmarks/results/charts/multistream_scalability.png" width="75%" alt="Recorded simulated multi-stream scalability benchmark"></p>

The results expose a real engineering trade-off: throughput plateaus and drops increase beyond two streams on this 4 GB GPU. The practical low-drop operating range under this protocol is approximately one to two streams, not eight physical cameras.

A separate 180-second FP16 soak processed **8,886 frames with zero recorded errors**, averaging 49.3 FPS. This is a short stability test, not 24/7 reliability certification.

The synthetic occupancy evaluation achieved precision/recall/F1 of 1.0 using controlled ground-truth inputs. It verifies event logic in that scenario; it is **not** detector accuracy, real-world tracking accuracy or an independently labeled restaurant evaluation.

Full methods, caveats and commands: [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).

## MLOps and delivery

### Model lifecycle

Measured benchmark artifacts feed an MLflow registry workflow. Model variants were compared, promoted to Staging and Production, rolled back to a previous version and restored in the local demonstration.

The evaluation script checks applicable recorded throughput and latency metrics (defaults: at least 5 FPS and p95 at most 250 ms). CI uses checked-in CUDA benchmark evidence; hosted CI runs CPU tests and a synthetic ground-truth harness, not a fresh GPU benchmark.

### Continuous integration

[CI #5 — verified successful](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/runs/48956020174), December 12, 2026.

- Python unit/integration tests: **36 passed, 1 skipped**, 73% reported coverage.
- Synthetic occupancy evaluation, CPU ground-truth benchmark and evaluation gate.
- Ruff lint and React/TypeScript production build.
- Full API and slim image Docker builds.
- Trivy high/critical filesystem vulnerability scan (reporting mode; non-blocking).

CI runs on pushes and pull requests to the configured main/master branches. The Trivy scan completing successfully does not establish that the repository is vulnerability-free.

### Continuous delivery — Azure Container Apps

[Azure Deploy #2 — verified successful](https://github.com/mortadhaghnimi/RestaurantOps-AI/actions/runs/48956495510), December 12, 2026.

```mermaid
flowchart LR
    A["Manual dispatch + APPROVE"] --> B["Model evaluation"]
    B --> C["Azure OIDC login"]
    C --> D["Build slim image"]
    D --> E["Unique tag / ACR push"]
    E --> F["Update Container App"]
    F --> G["Verify intended active revision"]
    G --> H["Revision + production health"]
    H --> I["Authenticated ingest"]
    I --> J["Deployment summary"]
    F -. "Failure after update" .-> R["Conditional rollback"]
    G -. "Failure" .-> R
    H -. "Failure" .-> R
    I -. "Failure" .-> R
```

| Delivery stage | Verified run outcome |
|---|---|
| Explicit approval and model evaluation | Passed |
| Federated Azure OIDC authentication | Passed |
| Slim image build, unique tag check and registry push | Passed |
| Container App image update and intended single-mode revision verification | Passed |
| Revision and production health checks | Passed |
| Authenticated event ingestion | Passed |
| Rollback | Skipped — successful deployment |

The workflow uses a federated managed identity rather than a long-lived Azure client secret, unique per-run image tags, main-restricted deployment environment, scoped job permissions and mandatory smoke tests. Deployment is manual only; a README push does not trigger Azure deployment. Required environment reviewers are not configured as a verified control.

#### Engineering lesson: revision-aware deployment verification

The first remote deployment failed during readiness verification because Azure's latest-ready-revision metadata could be null even when a revision was active. A successful health response alone could also come from the previous image.

The revised verifier ([scripts/azure_cd_revision.py](scripts/azure_cd_revision.py)) checks the intended image, active/provisioned revision metadata, a unique revision suffix, revision-specific health and production health before accepting authenticated ingest. Regression tests cover the revision verification logic.

The second run passed end to end. The conditional rollback path exists, and local Kubernetes and MLflow rollback demonstrations were executed; **successful automated Azure rollback verification has not been demonstrated**. See [workflow documentation](docs/github-cicd.md).

## Quick start

### Prerequisites

Python 3.11+ (CI uses 3.12), Node.js 22 for the frontend build, and Git. Docker is optional for the full local stack; NVIDIA GPU and compatible CUDA-enabled PyTorch are optional for accelerated inference.

### Local API and dashboard (Windows PowerShell)

From the cloned repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
Copy-Item .env.example .env
restaurantops-api
```

In a second terminal:

```powershell
cd dashboard
npm ci
npm run dev
```

Open http://127.0.0.1:5173. Use the webcam controls for real-camera inference. For a camera-free demonstration, set `SYNTHETIC_DEMO=true` and `DEFAULT_VIDEO_SOURCE=synthetic` in the local `.env` before starting the API. Use development credentials only in a trusted local environment.

For isolated CUDA installation, see [CUDA setup](docs/setup-cuda.md). More details: [Windows setup](docs/setup-windows.md).

### Full local stack

```bash
docker compose up --build -d
docker compose ps
```

| Local service | Address |
|---|---|
| FastAPI | http://localhost:8000/docs |
| React dashboard | http://localhost:8088 |
| MLflow | http://localhost:5000 |
| Prometheus | http://localhost:9091 |
| Grafana | http://localhost:3000 |

This Compose configuration is for trusted local development, not public internet exposure. Replace development credentials, restrict ports and review authentication before any external deployment.

### Run tests and reproduce benchmarks

```bash
pytest -q
ruff check src tests
python scripts/eval_occupancy_synthetic.py --frames 40
```

After installing the separate CUDA environment:

```bash
python scripts/bench_harness.py --frames 100 --device cuda --tag local3050_fp32
python scripts/bench_harness.py --frames 60 --device cpu --tag local_cpu_fp32
python scripts/gpu_soak.py --minutes 3 --device cuda --fp16
python scripts/plot_benchmarks.py
```

Hardware, model settings and source protocol affect results; compare matching configurations. Full reproduction commands and reports are in [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).

## Repository guide

| Location | Purpose |
|---|---|
| `src/restaurantops/` | API, computer vision, tracking, events and application logic |
| `dashboard/` | React/TypeScript manager interface |
| `configs/` | Zone configuration |
| `scripts/` | Benchmark, evaluation, export and deployment verification utilities |
| `tests/` | Automated tests |
| `benchmarks/results/` | Recorded benchmark artifacts and charts |
| `mlops/` | Model evaluation and lifecycle utilities |
| `monitoring/` | Prometheus and Grafana configuration |
| `infra/terraform/` | Azure infrastructure definitions |
| `hpc/clipper/`, `notebooks/` | Prepared additional hardware benchmark workflows |
| `.github/workflows/` | CI and manually triggered Azure CD |

Supporting documentation: [technical audit](TECHNICAL_AUDIT.md) (initial deployment snapshot), [Azure deployment](AZURE_DEPLOYMENT.md), [CI/CD implementation](docs/github-cicd.md), [cost report](COST_REPORT.md).

## Privacy, security and cost

- Temporary anonymous track identifiers; no facial recognition, biometric identification or employee ranking.
- Raw video is not stored by default or sent to the cloud ingest API. Annotated previews are local and must be access-controlled.
- Authenticated cloud ingestion, environment-based configuration, and OIDC authentication for deployment.
- A slim, scale-to-zero Azure API (zero to one replica), no cloud GPU, and no managed database provisioned for the prototype.
- ACR Basic and logs can incur costs even when the API scales to zero. Budget alerts are not hard spending caps. See the [cost report](COST_REPORT.md) before provisioning or retaining resources.

These design choices do not constitute a completed privacy compliance, penetration testing or public-release security audit. Never commit real secrets, raw footage, private event data or Terraform state.

## Limitations and next steps

This project is a validated engineering prototype, not a commercial production deployment.

- Real restaurant detection/tracking accuracy, ID-switch rate and labeled occupancy evaluation remain unmeasured.
- Multi-stream stress uses simulated sources, not a physical camera installation.
- TensorRT export was unsuccessful on the Windows laptop; Clipper and Colab benchmark workflows are prepared but additional performance results are not claimed.
- Cloud API persistence, load testing, fault tolerance and long-running stability require further validation.
- Automated cloud rollback confirmation remains outstanding. Production auth fail-closed checks, secret workflow hardening, and AGPL attribution docs are in-tree; live Azure manager-login disable awaits explicit apply approval.

## License

- **RestaurantOps code:** [Apache-2.0](LICENSE)
- **Optional Ultralytics YOLO detector/weights:** [AGPL-3.0](NOTICE) (not relicensed). Network use or distribution of that component requires AGPL compliance, an Ultralytics Enterprise license, or a permissive detector swap behind `PersonDetector`.
- Attribution and source-availability notes: [`NOTICE`](NOTICE)

Existing YOLOv8n benchmark artifacts remain valid evidence for the configuration that produced them; swapping detectors does not rewrite history.

---

**Mortadha Ghnimi** · AI/ML Engineer & Graduate Researcher  
[Portfolio](https://mortadhaghnimi.github.io/) · [GitHub](https://github.com/mortadhaghnimi)
