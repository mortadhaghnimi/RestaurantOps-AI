# Create / rotate resto-api-secrets without committing credential values.
# Usage (from repo root):
#   powershell -File infra/k8s/create-secrets.ps1
# Optional: pass your own values via env vars API_KEY, JWT_SECRET, DATABASE_URL.

$ErrorActionPreference = "Stop"
$ns = "restaurantops"

function New-SecretValue([int]$Bytes = 32) {
  $buf = New-Object byte[] $Bytes
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buf)
  return [Convert]::ToBase64String($buf).TrimEnd("=") -replace "[+/]", "x"
}

if (-not $env:API_KEY) { $env:API_KEY = New-SecretValue 24 }
if (-not $env:JWT_SECRET) { $env:JWT_SECRET = New-SecretValue 48 }
if (-not $env:DATABASE_URL) { $env:DATABASE_URL = "sqlite:////data/restaurantops.db" }

kubectl get ns $ns 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
  kubectl apply -f infra/k8s/namespace.yaml
}

kubectl -n $ns create secret generic resto-api-secrets `
  --from-literal=API_KEY="$env:API_KEY" `
  --from-literal=JWT_SECRET="$env:JWT_SECRET" `
  --from-literal=DATABASE_URL="$env:DATABASE_URL" `
  --dry-run=client -o yaml | kubectl apply -f -

Write-Host "Secret resto-api-secrets applied in namespace $ns (values not printed)."
# Clear process env copies if we generated them in this shell only when caller wants:
# Remove-Item Env:API_KEY, Env:JWT_SECRET -ErrorAction SilentlyContinue
