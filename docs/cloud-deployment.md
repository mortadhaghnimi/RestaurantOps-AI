# Cloud deployment (optional)

**Do not provision paid resources or enter payment information from this project.**

## Principle

Run computer vision on the edge (restaurant PC / future appliance). Cloud hosts API, database, dashboard, and artifact storage. Transmit **events and aggregates**, not continuous video.

## Primary: AWS (Academy / free credits)

| Resource | Purpose | Est. cost if billed |
|----------|---------|---------------------|
| EC2 t3.small | API + dashboard static host | ~$15–25/mo on-demand |
| EBS 20 GB gp3 | Disk | ~$1.6/mo |
| S3 | Model artifacts, exports | cents–low dollars |
| RDS Postgres (optional) | Managed DB | often larger than EC2; prefer Compose Postgres on EC2 for cheapest lab |

Terraform templates live in `infra/terraform/aws` with `enable_provisioning=false` by default.

## Fallback: Azure for Students

Use a single resource group with App Service + Postgres only after eligibility is confirmed. Templates: `infra/terraform/azure`.

## Deployment steps (when access exists)

1. Confirm credits / academy lab rules.
2. Set `enable_provisioning=true` intentionally.
3. Build/push the API image.
4. Configure secrets via environment / SSM / Key Vault — never commit `.env`.
5. Point edge workers at the API with `X-API-Key` or JWT.
6. Verify `/api/v1/health` and Prometheus scrapes.

## Cost control

- Stop EC2 when idle.
- Never upload raw CCTV to object storage by default.
- Prefer SQLite/local Postgres for demos.
