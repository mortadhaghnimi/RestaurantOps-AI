# COST_REPORT — Azure for Students ($100 credit)

**Status:** Deployment **provisioned** after approval (`APPROVE Azure deploy under $5`).  
**Target:** ideally **<$1** for the initial experiment; hard portfolio cap **<$5**.

## Subscription

| Item | Value |
|------|-------|
| Offer | Azure for Students |
| Subscription | Enabled |
| Spending limit | **Preserve** — never remove / never PAYG |
| Allowed regions (policy) | canadacentral, germanywestcentral, denmarkeast, swedencentral, belgiumcentral |

## Billable resources created

| Resource | Est. if left 30 days | Est. short demo (hours–1 day) |
|----------|----------------------|-------------------------------|
| Resource group | $0 | $0 |
| Container Apps Environment | ~$0 | ~$0 |
| Container App Consumption (`min=0`) | Near $0 idle + tiny active | **~$0.05–0.50** |
| Log Analytics (capped ingest) | Low if quiet | **~$0.00–0.20** |
| **ACR Basic** | **~$5/mo** if kept | **~$0.10–0.20**/day pro-rated |
| Budget alert | $0 | $0 |

**Total observed strategy:** smoke test + scale-to-zero → expect **well under $1** if **`az group delete -n restoai-rg`** runs within ~24h.  
If ACR is left for a month, expect ~$5 ACR + residual logs — **delete the RG when the demo is done**.

## Cost controls applied

- `minReplicas=0`, `maxReplicas=1`, 0.25 CPU / 0.5Gi
- No managed database, no AKS, no GPU
- Slim image (no torch in cloud)
- RG budget notification **$1** (`restoai-cap1`) — email at 80% (not a hard stop)
- Student spending limit retained

## Cleanup

```powershell
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path
az group delete --name restoai-rg --yes --no-wait
```
