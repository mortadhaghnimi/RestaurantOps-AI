# RestaurantOps AI — Technical Audit (Updated)

**Date:** 2026-12-12 (Azure deploy + edge→cloud validation)  
**Rule:** Distinguish implemented / executed / tested / configured / planned. No fabricated metrics.

Companions: `ARCHITECTURE.md`, `BENCHMARK_REPORT.md`, `COST_REPORT.md`, `AZURE_DEPLOYMENT.md`, `docs/github-cicd.md`.

---

## 1. Verified technology stack

| Layer | Technology | Status |
|-------|------------|--------|
| Detection | YOLOv8n (Ultralytics) | Local CUDA **executed** |
| Edge runtime | PyTorch 2.6.0+cu124 / RTX 3050 Ti | **~53 FPS** FP32, p95 **~17 ms** |
| Edge→cloud | `CloudEventClient` + `/api/v1/ingest/events` | **Executed** vs Azure HTTPS |
| Cloud API | Azure Container Apps (slim image) | **Deployed** |
| Local Compose | API, React, Postgres, MLflow, Prometheus, Grafana | **Executed** |
| MLflow lifecycle | Register / promote / rollback | **Executed** |
| Kind | Deploy / scale / recover / rollback | **Executed** |
| Tests | Pytest | **25 passed** (local re-run for publish prep) |
| CI/CD | GitHub Actions CI + manual OIDC Azure deploy | **Configured**; remote Actions pending your publish |
| IaC | Terraform Azure (canadacentral) | Validated; live create via Azure CLI |
| Clipper / Colab | Scripts/notebook | Prepared, not run tonight |

---

## 2. Azure deployment (LIVE)

| Item | Value |
|------|--------|
| URL | `https://restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io` |
| Region | **canadacentral** (student policy; `eastus` blocked) |
| RG | `restoai-rg` |
| Resources | LAW, ACR Basic, CAE, Container App `restoai-api` |
| Scale | `minReplicas=0`, `maxReplicas=1`, 0.25 vCPU / 0.5Gi |
| Smoke | Health **200**; ingest **200**; occupancy live **200** (edge-ingested) |
| Edge client | `CloudEventClient` → `sent: 1` |
| Cost gate | Approved under $5; target **<$1** short demo; $1 budget notify |
| Cleanup | `az group delete --name restoai-rg --yes --no-wait` |

---

## 3. Architecture

Local edge: webcam/CUDA YOLO → anonymous tracks → zones → events.  
Azure: HTTPS ingest + occupancy API (no raw video, no cloud GPU).  
Compose/Kind remain local platform proofs.

---

## 4. Preserved local GPU benchmarks

| Metric | Result |
|--------|--------|
| CUDA FP32 vs CPU | **53.3 vs 31.5 FPS** (~1.7×) |
| CUDA FP32 p95 | **~16.8 ms** |
| Soak 3 min | **8886 frames / 0 errors** |

---

## 5. Platform evidence (same day)

| Item | Result |
|------|--------|
| Docker Compose | Healthy stack; Prometheus `up`; Grafana OK |
| MLflow | Production promote + rollback demo |
| Kind | Port-forward health/ingest 200; scale/undo |
| Pytest | 25 passed |

---

## 6. Remaining limitations

1. ACR Basic costs ~$5/mo if RG not deleted — delete after demo.  
2. Budget alerts are notifications, not hard caps; rely on spending limit + delete.  
3. Cloud API is ingest/analytics slim image — CV stays on edge.  
4. Remote GitHub Actions not verified on GitHub.  
5. Clipper/Colab/TensorRT not executed tonight.  
6. Multi-stream benches used **simulated** sources.

---

## 7. Reproduction

```powershell
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path
curl https://restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io/api/v1/health
docker compose up --build -d
.\tools\kind.exe get clusters
```
