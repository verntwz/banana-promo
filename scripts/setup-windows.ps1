# One-time setup on Windows. Run from the project folder:
#   powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Test-Cmd($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

if (-not (Test-Cmd git)) {
    Write-Host "Git is missing. Install it from https://git-scm.com/download/win, open a new PowerShell, and run this again." -ForegroundColor Red
    exit 1
}
if (-not (Test-Cmd uv)) {
    Write-Host "Installing uv (Python package manager)..." -ForegroundColor Cyan
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    if (-not (Test-Cmd uv)) {
        Write-Host "uv was installed. Open a new PowerShell window and run this script again." -ForegroundColor Yellow
        exit 1
    }
}
if (-not (Test-Cmd tailscale)) {
    Write-Host "Tailscale is not on PATH. Install it from https://tailscale.com/download, or ignore this if you will share the app another way." -ForegroundColor Yellow
}

if (-not (Test-Path .env)) {
    Copy-Item .env.demo.example .env
    Write-Host "Created .env from .env.demo.example. Open .env and set DEMO_PASSWORD." -ForegroundColor Yellow
}

Write-Host "Installing Python packages (first time takes a few minutes)..." -ForegroundColor Cyan
uv sync
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "Generating the data, documents, knowledge graph and search index..." -ForegroundColor Cyan
uv run python -m data.generate
if ($LASTEXITCODE -ne 0) { exit 1 }
uv run python -m copilot.build_all
if ($LASTEXITCODE -ne 0) { exit 1 }

Write-Host "Training the forecast (cached for later)..." -ForegroundColor Cyan
uv run python -c "from app.simulator import fit_models; fit_models()"

Write-Host ""
Write-Host "Setup done. Next: start the model server, then run scripts\start-demo.ps1" -ForegroundColor Green
