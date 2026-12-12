# AZURE_DEPLOYMENT — RestaurantOps AI

**Deployment status:** **LIVE** (Azure for Students, Canada Central)  
**Approval:** `APPROVE Azure deploy under $5` recorded 2026-12-12.

## Public HTTPS endpoint

| Item | Value |
|------|--------|
| API base URL | `https://restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io` |
| Health | `GET /api/v1/health` → **200** |
| Ingest | `POST /api/v1/ingest/events` (header `X-API-Key`) → **200** |
| Occupancy | `GET /api/v1/occupancy/live` (API key) → **200** after ingest |

API key is stored locally in `.azure-deploy.json` (gitignored). Do not commit it.

## Resource inventory (`restoai-rg`)

| Name | Type | Location | Notes |
|------|------|----------|-------|
| restoai-rg | Resource group | eastus (container) | Holds CA resources in canadacentral |
| restoai-law | Log Analytics | canadacentral | Daily cap ~0.2 GB attempted; 30d retention |
| restoai27wucr | ACR Basic | canadacentral | Image host (largest ongoing cost if left forever) |
| restoai-cae | Container Apps Environment | canadacentral | Consumption |
| restoai-api | Container App | canadacentral | `minReplicas=0`, `max=1`, 0.25 vCPU / 0.5Gi |

Student region policy allowed: `canadacentral`, `germanywestcentral`, `denmarkeast`, `swedencentral`, `belgiumcentral` (not `eastus`).

## Architecture choices (cost)

- Slim API image (`Dockerfile.slim`) — ingest/analytics only; **no GPU / no YOLO in cloud**
- Scale-to-zero Container Apps Consumption
- SQLite ephemeral (no managed DB)
- HTTPS via Container Apps ingress
- Local edge keeps CUDA + webcam; only anonymous events go to Azure

## Edge → Azure smoke (verified)

```powershell
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path
$cfg = Get-Content .\.azure-deploy.json | ConvertFrom-Json
$env:CLOUD_INGEST_URL = "https://$($cfg.FQDN)"
$env:CLOUD_API_KEY = $cfg.API_KEY
.\.venv-cuda\Scripts\python.exe -c "from restaurantops.edge.cloud_client import CloudEventClient; import time,os; c=CloudEventClient(os.environ['CLOUD_INGEST_URL'], os.environ['CLOUD_API_KEY']); print(c.send_events([{'event_id':'demo','event_type':'table_occupied','timestamp':time.time()}], None))"
```

Observed: `CloudEventClient` → `{'sent': 1, 'flushed': 0, 'buffered': 0}`; occupancy live reflected edge-ingested tables.

## Budget / spending limit

- Subscription: **Azure for Students** (spending limit preserved — do not upgrade to PAYG)
- RG budget notification `restoai-cap1` at **$1** (80% email alert) — **notification only, not a hard cap**
- Target experiment spend: **under $1** for short demo; delete RG when finished to stop ACR Basic (~$5/mo if left)

## Cleanup (stops billable resources)

```powershell
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path
az group delete --name restoai-rg --yes --no-wait
```

## Terraform note

Initial live deploy used Azure CLI for speed after region-policy discovery. Terraform defaults updated to `canadacentral`; set `enable_provisioning=true` only for future repro after importing or destroying/recreating the RG intentionally.

## GitHub Actions CD (manual)

Configured in `.github/workflows/azure-deploy.yml` (OIDC, slim image, smoke, rollback).  
**Does not auto-deploy on push.** Setup: [docs/github-cicd.md](docs/github-cicd.md).
