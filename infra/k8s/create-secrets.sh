#!/usr/bin/env bash
# Create / rotate resto-api-secrets without committing credential values.
set -euo pipefail
NS=restaurantops
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

gen() { openssl rand -base64 "$1" | tr -d '\n=+/'; }

API_KEY="${API_KEY:-$(gen 32)}"
JWT_SECRET="${JWT_SECRET:-$(gen 48)}"
DATABASE_URL="${DATABASE_URL:-sqlite:////data/restaurantops.db}"

kubectl get ns "$NS" >/dev/null 2>&1 || kubectl apply -f "$ROOT/infra/k8s/namespace.yaml"

kubectl -n "$NS" create secret generic resto-api-secrets \
  --from-literal=API_KEY="$API_KEY" \
  --from-literal=JWT_SECRET="$JWT_SECRET" \
  --from-literal=DATABASE_URL="$DATABASE_URL" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "Secret resto-api-secrets applied in namespace ${NS} (values not printed)."
unset API_KEY JWT_SECRET
