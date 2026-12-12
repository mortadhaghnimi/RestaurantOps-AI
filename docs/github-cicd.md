# GitHub CI/CD — RestaurantOps AI

Repository: `mortadhaghnimi/RestaurantOps-AI`

Local CUDA inference stays on the edge. Azure hosts the **slim** ingest/analytics API only (`Dockerfile.slim`, `minReplicas=0`, `maxReplicas=1`).

## Workflows

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `.github/workflows/ci.yml` | push / PR to `main` | Pytest, Ruff, frontend build, Docker builds, Trivy FS scan, model eval gate |
| `.github/workflows/azure-deploy.yml` | **manual** `workflow_dispatch` only | OIDC → build slim → ACR push (immutable tags) → Container App update → Single-mode revision verify → health + ingest smoke → conditional rollback |

Deploy does **not** run on push. Confirm gate requires `confirm_cost=APPROVE`.

## Provisioned Azure + GitHub (current)

| Item | Value |
|------|--------|
| Resource group | `restoai-rg` |
| Container App | `restoai-api` |
| ACR | `restoai27wucr` |
| Identity | User-assigned managed identity with **Contributor** (RG) and **AcrPush** (ACR) |
| GitHub Environment | `azure-production`, deployment branches restricted to **`main`** |
| OIDC | Federated credential using **immutable repository + owner IDs** (not mutable name-only subject) |
| Required reviewers | **Not claimed** — environment is main-restricted; add reviewers in GitHub UI if you want an extra human gate |

### Repository secrets

| Secret | Purpose |
|--------|---------|
| `AZURE_CLIENT_ID` | App / managed identity client ID for OIDC |
| `AZURE_TENANT_ID` | Directory (tenant) ID |
| `AZURE_SUBSCRIPTION_ID` | Azure for Students subscription ID |
| `SMOKE_API_KEY` | **Required** for deploy smoke ingest (`X-API-Key`); never logged |

### Repository variables

| Variable | Example |
|----------|---------|
| `AZURE_RESOURCE_GROUP` | `restoai-rg` |
| `AZURE_CONTAINER_APP` | `restoai-api` |
| `AZURE_ACR_NAME` | `restoai27wucr` |
| `AZURE_APP_FQDN` | `restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io` |

## Deploy workflow security properties

- Default `permissions: contents: read`; **`id-token: write` only on the `deploy` job**
- Shell steps receive inputs/secrets/vars via **`env:`** (no `${{ }}` interpolation inside scripts)
- Image tags validated; composed as `<base>-r<run_id>-a<attempt>` so re-runs never overwrite ACR tags; **existing tags refused** (fail-closed ACR listing)
- Rollback runs **only if** `containerapp update` was attempted (`update.attempted=true`)
- App uses **Single** revision mode (`ingress.traffic` is null); workflow does **not** set traffic weights
- Each deploy/rollback uses a unique `--revision-suffix` (`d|b` + run id + attempt). Readiness does **not** require `latestReadyRevisionName` (observed **null** while revisions are Active/Healthy)
- Success requires template + **active provisioned** revision image match (via revision list metadata), revision FQDN from Azure (`properties.fqdn`), revision + production health, then authenticated ingest. HTTP 200 alone from a previous image is not success
- `healthState` null/None is allowed; Unhealthy/Failed is not. Safe diagnostics dump on verify timeout
- Ingest smoke uses a **unique** `event_id` per run and `occupancy: null` (event row only; avoids overwriting live occupancy)
- Rollback uses a unique suffix, then confirms previous image active + revision/production health (`confirmed` vs `submitted`/`unconfirmed`)

## Manual deploy steps

1. Actions → **Azure Deploy** → **Run workflow** (branch `main`).
2. Set `confirm_cost` to exactly `APPROVE`.
3. Leave `image_tag` empty (base=`github.sha`) or supply a custom base; final tag always includes `-r<run_id>-a<attempt>`.
4. Watch: gate → eval → OIDC → build → tag guard → push → update → Single-mode revision verify → health → ingest.
5. On post-update failure, inspect `rollback_status` in the summary job.

```powershell
curl.exe -sS "https://restoai-api.grayground-dbccf0de.canadacentral.azurecontainerapps.io/api/v1/health"
```

## Cost note

ACR Basic is the main recurring cost if `restoai-rg` is kept. Cleanup:

```powershell
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path
az group delete --name restoai-rg --yes --no-wait
```
