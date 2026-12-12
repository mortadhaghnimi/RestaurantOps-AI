# Azure Container Apps — remediate default manager credentials (APPROVAL REQUIRED).
# Recommended cloud-ingest posture: disable password login; keep API_KEY/JWT as secret refs.
#
# Dry-run (default): prints planned actions only — never prints secret values.
# Apply:  powershell -File scripts/azure_remediate_manager_auth.ps1 -Apply
#
# Prerequisites: az login, Contributor on restoai-rg, containerapp extension.

param(
  [switch]$Apply,
  [string]$ResourceGroup = "restoai-rg",
  [string]$AppName = "restoai-api"
)

$ErrorActionPreference = "Stop"
$env:Path = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin;" + $env:Path

Write-Host "=== Azure manager-auth remediation plan ==="
Write-Host "App: $AppName / RG: $ResourceGroup"
Write-Host "Action 1: Set env MANAGER_AUTH_ENABLED=false (API-key-only cloud API)"
Write-Host "Action 2: Ensure API_KEY and JWT_SECRET remain secret references (unchanged)"
Write-Host "Action 3: Probe /api/v1/auth/login with default manager/changeme expects HTTP 403"
Write-Host "Action 4: Probe unauthenticated /api/v1/tables/layout expects HTTP 401"
Write-Host ""

if (-not $Apply) {
  Write-Host "Dry-run only. Re-run with -Apply after explicit approval."
  exit 0
}

Write-Host "Applying MANAGER_AUTH_ENABLED=false ..."
az containerapp update `
  -n $AppName `
  -g $ResourceGroup `
  --set-env-vars "MANAGER_AUTH_ENABLED=false" `
  --output none

$fqdn = az containerapp show -n $AppName -g $ResourceGroup --query "properties.configuration.ingress.fqdn" -o tsv
$body = Join-Path $env:TEMP "resto-login-probe.json"
Set-Content -Path $body -Value '{"username":"manager","password":"changeme"}' -NoNewline
$login = curl.exe -sS -o NUL -w "%{http_code}" --max-time 45 `
  -H "Content-Type: application/json" --data-binary "@$body" `
  "https://$fqdn/api/v1/auth/login"
Remove-Item $body -Force -ErrorAction SilentlyContinue
$layout = curl.exe -sS -o NUL -w "%{http_code}" --max-time 45 "https://$fqdn/api/v1/tables/layout"

Write-Host "VERIFY login_default=$login (expect 403)"
Write-Host "VERIFY unauth_layout=$layout (expect 401)"

if ($login -ne "403" -and $login -ne "401") {
  Write-Host "UNEXPECTED: default manager login still appears accepted ($login)"
  exit 1
}
if ($layout -ne "401") {
  Write-Host "UNEXPECTED: unauthenticated layout status=$layout"
  exit 1
}
Write-Host "Remediation applied and verified (no secrets printed)."
