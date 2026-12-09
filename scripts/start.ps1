<#
 Football Universe - local launcher for Windows (no internet, no Docker).
 Checks the Python environment, builds the browser app if needed, starts the server and opens the browser.
 Usage:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1 [-Port 8000] [-Saves <folder>] [-Snapshot <file>] [-NoBrowser]
 -Snapshot  pins the Transfermarkt snapshot used for real/hybrid worlds (default: data\tm_live\snapshots\latest.json when it exists).
#>
param([int]$Port = 8000, [string]$Saves = "", [string]$Snapshot = "", [switch]$NoBrowser)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root
function Fail($msg) { Write-Host ""; Write-Host "ERROR: $msg" -ForegroundColor Red; Write-Host ""; Read-Host "Press Enter to close"; exit 1 }

$serve = Join-Path $root ".venv\Scripts\fu-serve.exe"
if (-not (Test-Path $serve)) {
  Write-Host "First run: creating the Python environment (needs Python 3.11+ already installed; downloads packages once)..."
  $py = Get-Command python -ErrorAction SilentlyContinue
  if (-not $py) { Fail "Python was not found. Install Python 3.11 or newer from python.org and run this script again." }
  & python -m venv .venv; if ($LASTEXITCODE -ne 0) { Fail "Could not create the virtual environment." }
  & .\.venv\Scripts\python.exe -m pip install -e . ; if ($LASTEXITCODE -ne 0) { Fail "pip install failed. Check your internet connection (needed only for this first run)." }
}
$dist = Join-Path $root "web\dist\index.html"
if (-not (Test-Path $dist)) {
  $npm = Get-Command npm -ErrorAction SilentlyContinue
  if (-not $npm) { Fail "The browser app is not built and Node.js was not found. Install Node.js 18+ (nodejs.org) and run this script again." }
  Write-Host "Building the browser app (first run only)..."
  Push-Location web
  try { if (-not (Test-Path "node_modules")) { & npm install; if ($LASTEXITCODE -ne 0) { Fail "npm install failed." } }
        & npm run build; if ($LASTEXITCODE -ne 0) { Fail "npm run build failed." } } finally { Pop-Location }
}
if ($Saves -eq "") { $Saves = Join-Path $root "saves" }
New-Item -ItemType Directory -Force -Path $Saves | Out-Null
if ($Snapshot -eq "") { $cand = Join-Path $root "data\tm_live\snapshots\latest.json"; if (Test-Path $cand) { $Snapshot = $cand } }
if ($Snapshot -ne "") { $env:FU_TM_SNAPSHOT = $Snapshot; Write-Host "Real-data snapshot: $Snapshot" } else { Write-Host "No real-data snapshot found: synthetic worlds are fully available, real/hybrid need data (see docs\ALPHA_RELEASE_NOTES.md)." }
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) { Fail "Port $Port is already in use. Close the other program or run with -Port 8001." }
Write-Host "Saves folder: $Saves"
Write-Host "Starting Football Universe at http://localhost:$Port  (close this window to stop it)"
if (-not $NoBrowser) { Start-Job -ScriptBlock { param($p) Start-Sleep -Seconds 4; Start-Process "http://localhost:$p" } -ArgumentList $Port | Out-Null }
& $serve --saves $Saves --port $Port
if ($LASTEXITCODE -ne 0) { Fail "The server stopped with an error (code $LASTEXITCODE). See the messages above." }
