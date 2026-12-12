# GitHub publishing + CI/CD (Azure OIDC)

This guide prepares RestaurantOps AI for publication under **your** GitHub account.  
Agents must **not** commit, push, create remotes, or trigger Azure deploys for you.

## What is automated

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `.github/workflows/ci.yml` | push / PR to `main` or `master` | Pytest, Ruff, frontend build, Docker builds (CPU + slim), advisory Trivy, model eval gate |
| `.github/workflows/azure-deploy.yml` | **manual** `workflow_dispatch` only | OIDC login → build `Dockerfile.slim` → push ACR → update Container App → health/ingest smoke → rollback previous image on failure |

Local CUDA / webcam inference stays on the edge. Cloud deploys the **slim** ingest/analytics API only (`minReplicas=0` preserved).

## Pre-publish hygiene (already prepared locally)

Do **not** commit:

- `.env`, `.azure-*.json` (contain API keys / subscription material)
- `data/models/*.pt`, `*.onnx`
- `.venv*`, `node_modules`, `tools/`, local DBs

Safe to publish: source, configs, Compose, Kind manifests, Terraform, measured benchmark JSON (paths sanitized), docs, workflows.

---

## 1) Create the GitHub repository (manual)

On github.com (account `mortadhaghnimi`):

1. **New repository** → name e.g. `RestaurantOps-AI` (public or private).
2. Do **not** initialize with README/license if you will push this existing tree.
3. Copy the remote URL (`https://github.com/mortadhaghnimi/<repo>.git` or SSH).

---

## 2) Exact Git commands (you run these)

From the project root (PowerShell):

```powershell
cd <repo-root>

# Optional: prefer main as default branch name
git branch -M main

# Review what will be published (secrets should NOT appear)
git status
git check-ignore -v .env .azure-deploy.json data/models/yolov8n.pt

# Stage intentionally (review before commit)
git add .gitignore .env.example .github LICENSE README.md ARCHITECTURE.md `
  AZURE_DEPLOYMENT.md BENCHMARK_REPORT.md COST_REPORT.md TECHNICAL_AUDIT.md `
  Dockerfile Dockerfile.slim docker-compose.yml docker-compose.gpu.yml `
  pyproject.toml requirements.txt configs src tests scripts mlops monitoring `
  dashboard docs hpc infra notebooks benchmarks data
# Intentionally excluded: RESUME_ACHIEVEMENTS.md, docs/resume-bullets.md (local-only)

git status

# Commit with YOUR identity (do not use agent co-authors)
git commit -m "Initial RestaurantOps AI portfolio: edge CV, Azure API, CI/CD"

git remote add origin https://github.com/mortadhaghnimi/<repo>.git
git push -u origin main
```

If `git add` stages anything unexpected (`.env`, Azure JSON, model weights), unstage:

```powershell
git reset HEAD -- .env .azure-deploy.json data/models/
```

---

## 3) Required GitHub configuration

### A. Repository Actions permissions

Settings → Actions → General → allow Actions; Workflow permissions: **Read** (CI) is enough for CI; deploy job uses OIDC with `id-token: write` in the workflow.

### B. Environment `azure-production` (required for CD)

Settings → Environments → **New environment** → name: `azure-production`

- Enable **Required reviewers** (add yourself).
- Optional: deployment branch restriction = `main` only.

### C. Repository secrets

Settings → Secrets and variables → Actions → **Secrets**:

| Secret | Value |
|--------|--------|
| `AZURE_CLIENT_ID` | App registration (client) ID for the federated credential |
| `AZURE_TENANT_ID` | Directory (tenant) ID |
| `AZURE_SUBSCRIPTION_ID` | Azure for Students subscription ID |
| `SMOKE_API_KEY` | Same API key currently used by the Container App (`API_KEY` secret) — for ingest smoke only |

### D. Repository / environment variables

Settings → Variables (repository **or** environment `azure-production`):

| Variable | Example (match your live stack) |
|----------|----------------------------------|
| `AZURE_RESOURCE_GROUP` | `restoai-rg` |
| `AZURE_CONTAINER_APP` | `restoai-api` |
| `AZURE_ACR_NAME` | `restoai27wucr` |
| `AZURE_APP_FQDN` | `restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io` |

---

## 4) Azure OIDC app registration (exact CLI)

Run in a shell where `az` works (add CLI to PATH if needed):

```powershell
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path
az account show

# Values you need from GitHub after the repo exists:
$GH_ORG = "mortadhaghnimi"          # your user or org
$GH_REPO = "<repo>"                 # repository name
$SUB_ID = (az account show --query id -o tsv)
$TENANT = (az account show --query tenantId -o tsv)

# Create app + SP
$APP_NAME = "github-restaurantops-oidc"
az ad app create --display-name $APP_NAME --query appId -o tsv
# Save APP_ID from output:
$APP_ID = "<paste-appId>"
az ad sp create --id $APP_ID

# Federated credential for Environment azure-production (workflow_dispatch / jobs using environment)
# Subject for environment deployments:
$SUBJECT = "repo:${GH_ORG}/${GH_REPO}:environment:azure-production"

az ad app federated-credential create --id $APP_ID --parameters "{
  `"name`": `"github-azure-production`",
  `"issuer`": `"https://token.actions.githubusercontent.com`",
  `"subject`": `"$SUBJECT`",
  `"audiences`": [`"api://AzureADTokenExchange`"]
}"

# Least-privilege roles on existing RG only (no subscription Owner)
$RG = "restoai-rg"
$SP_OID = (az ad sp show --id $APP_ID --query id -o tsv)
az role assignment create --assignee-object-id $SP_OID --assignee-principal-type ServicePrincipal `
  --role "Contributor" --scope "/subscriptions/$SUB_ID/resourceGroups/$RG"
az role assignment create --assignee-object-id $SP_OID --assignee-principal-type ServicePrincipal `
  --role "AcrPush" --scope "/subscriptions/$SUB_ID/resourceGroups/$RG/providers/Microsoft.ContainerRegistry/registries/restoai27wucr"

Write-Host "Set GitHub secrets:"
Write-Host "AZURE_CLIENT_ID=$APP_ID"
Write-Host "AZURE_TENANT_ID=$TENANT"
Write-Host "AZURE_SUBSCRIPTION_ID=$SUB_ID"
```

Notes:

- Prefer **Contributor on `restoai-rg`** + **AcrPush on the ACR**, not subscription Owner.
- Federated subject must match how the job uses the Environment (`environment: azure-production`).
- Do **not** create client secrets for GitHub if OIDC works.

---

## 5) Verify the first CI run

1. After `git push`, open the repo → **Actions**.
2. Confirm workflow **CI** runs on `main`.
3. All jobs green: `Python tests + lint`, `Frontend build`, `Docker image builds`.
4. If eval gate fails, ensure `benchmarks/results/local3050_fp32_*.json` was pushed.

---

## 6) Verify the first Azure deploy (manual, after you approve)

1. Actions → **Azure Deploy** → **Run workflow**.
2. Set `confirm_cost` = `APPROVE`.
3. Approve the `azure-production` environment gate when prompted.
4. Watch steps: OIDC login → slim build → ACR push → Container App update → health smoke → optional ingest smoke.
5. On failure, the workflow attempts rollback to the previous image tag.
6. Manually confirm:

```powershell
curl.exe -sS https://restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io/api/v1/health
```

Do **not** enable auto-deploy on every push unless you intentionally change the workflow later.

---

## 7) Remaining manual checks

- First Actions run on GitHub (not executed from this agent session).
- OIDC federated credential subject must match your exact repo + environment name.
- ACR Basic remains the main recurring cost if `restoai-rg` is kept — delete the RG when demos finish (`COST_REPORT.md`).
- Dashboard is not deployed to Azure in the current slim architecture (API ingest/analytics only).
- Remote CD must only be triggered by you via `workflow_dispatch`.
