param(
  [string]$DataDir = "$env:USERPROFILE\.lumenx-web",
  [int]$Port = 17188,
  [string]$AdminUsername = "admin",
  [string]$AdminPassword = "",
  [switch]$Build
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$StaticDir = Join-Path $RepoRoot "static"
if ($Build -or -not (Test-Path (Join-Path $StaticDir "index.html"))) {
  Write-Host "[1/3] Building same-origin static frontend to ./static ..." -ForegroundColor Cyan
  Remove-Item Env:DOCKER_BUILD -ErrorAction SilentlyContinue
  Remove-Item Env:TAURI_BUILD -ErrorAction SilentlyContinue
  Remove-Item Env:NEXT_PUBLIC_API_URL -ErrorAction SilentlyContinue
  npm --prefix frontend run build
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  Write-Host "[1/3] Reusing existing ./static build (pass -Build to rebuild)." -ForegroundColor DarkGray
}

$Python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
  throw "Python venv not found at $Python"
}

$UsersFile = Join-Path $DataDir "auth_users.json"
if (-not (Test-Path $UsersFile)) {
  if (-not $AdminPassword) {
    $SecurePw = Read-Host -AsSecureString "Set initial admin password for '$AdminUsername' (min 8 chars)"
    $AdminPassword = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
      [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecurePw)
    )
  }
  if (-not $AdminPassword -or $AdminPassword.Length -lt 8) {
    throw "Admin password must be at least 8 characters."
  }
  Write-Host "[2/3] Bootstrapping admin account '$AdminUsername' in $DataDir ..." -ForegroundColor Cyan
  & $Python -m src.utils.user_accounts --data-dir $DataDir create --username $AdminUsername --display-name "Administrator" --role admin --password $AdminPassword
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  Write-Host "[2/3] Using existing account store at $UsersFile." -ForegroundColor DarkGray
}

$env:LUMENX_ACCESS_MODE = "remote"
$env:LUMENX_ACCESS_COOKIE_SECURE = "true"
Remove-Item Env:LUMENX_ADMIN_USERNAME -ErrorAction SilentlyContinue
Remove-Item Env:LUMENX_ADMIN_PASSWORD -ErrorAction SilentlyContinue

Write-Host "[3/3] Starting LumenX single-origin server on http://127.0.0.1:$Port ..." -ForegroundColor Green
Write-Host "In a second terminal, expose it with HTTPS using Cloudflare Tunnel:" -ForegroundColor Yellow
Write-Host "  cloudflared tunnel --url http://127.0.0.1:$Port" -ForegroundColor White
Write-Host ""

& $Python -m src.lumenx_server --data-dir $DataDir --static-dir $StaticDir --host 127.0.0.1 --port $Port --trusted-proxy-ips 127.0.0.1
