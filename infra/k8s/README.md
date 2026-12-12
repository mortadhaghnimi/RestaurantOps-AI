# Local Kubernetes (Kind) — functional smoke

Do **not** provision paid AKS for this portfolio demo.

## Prerequisites

```powershell
# once
winget install Kubernetes.kind
# kubectl already present on this machine
```

## Build image + create cluster

```powershell
docker build -f Dockerfile.slim -t restaurantops-api:slim .
.\tools\kind.exe create cluster --name restaurantops
.\tools\kind.exe load docker-image restaurantops-api:slim --name restaurantops
kubectl apply -f infra/k8s/namespace.yaml
# Create secrets first (values are generated locally and never committed)
powershell -File infra/k8s/create-secrets.ps1
# or: bash infra/k8s/create-secrets.sh
kubectl apply -f infra/k8s/api-deployment.yaml
kubectl -n restaurantops rollout status deploy/resto-api
kubectl -n restaurantops port-forward svc/resto-api 18080:80
# smoke: http://127.0.0.1:18080/api/v1/health
```

Production ConfigMap sets `MANAGER_AUTH_ENABLED=false` (API-key auth only). Provide a strong `API_KEY` and `JWT_SECRET` via `create-secrets.ps1` / `.sh`.

## Scale / recover / rollback

```powershell
kubectl -n restaurantops scale deploy/resto-api --replicas=2
kubectl -n restaurantops get pods
kubectl -n restaurantops delete pod -l app=resto-api --wait=false
kubectl -n restaurantops rollout undo deploy/resto-api
kubectl -n restaurantops scale deploy/resto-api --replicas=1
```

## Cleanup

```powershell
kind delete cluster --name restaurantops
```
