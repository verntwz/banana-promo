# Start the demo: checks the model server, starts the app, and shares it with Tailscale Funnel.
#   powershell -ExecutionPolicy Bypass -File scripts\start-demo.ps1
# Press Ctrl+C to stop sharing and stop the app.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$port = 8501

# Read .env (KEY=VALUE lines; text after # is a comment).
$cfg = @{}
if (Test-Path .env) {
    foreach ($line in Get-Content .env) {
        $l = ($line -split '#', 2)[0].Trim()
        if ($l -match '^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2].Trim() }
    }
} else {
    Write-Host "No .env file. Run scripts\setup-windows.ps1 first." -ForegroundColor Red; exit 1
}

# 1. Model server
$base = $cfg["OPENAI_BASE_URL"]; if (-not $base) { $base = "http://localhost:1235/v1" }
try {
    $models = Invoke-RestMethod "$base/models" -TimeoutSec 5
    Write-Host ("Model server OK: {0}" -f $models.data[0].id) -ForegroundColor Green
} catch {
    Write-Host "Cannot reach the model server at $base." -ForegroundColor Red
    Write-Host "Open your model app, load the model, and start its local server. Then run this again."
    exit 1
}

# 2. Data
if (-not (Test-Path data\banana.duckdb)) {
    Write-Host "No data yet. Building it (one time)..." -ForegroundColor Cyan
    uv run python -m data.generate; uv run python -m copilot.build_all
}
if (-not $cfg["DEMO_PASSWORD"]) {
    Write-Host "Warning: DEMO_PASSWORD is empty in .env. Anyone with the link can use the app." -ForegroundColor Yellow
}

# 3. App (only on this PC; Tailscale Funnel shares it)
New-Item -ItemType Directory -Force .cache | Out-Null
$app = Start-Process -FilePath "uv" -PassThru -WindowStyle Hidden `
    -ArgumentList @("run", "streamlit", "run", "app/main.py", "--server.address", "127.0.0.1",
                    "--server.port", "$port", "--server.headless", "true") `
    -RedirectStandardOutput ".cache\streamlit.log" -RedirectStandardError ".cache\streamlit.err.log"
Write-Host "Starting the app..." -NoNewline
$ready = $false
for ($i = 0; $i -lt 120; $i++) {
    try {
        if ((Invoke-WebRequest "http://127.0.0.1:$port/_stcore/health" -UseBasicParsing -TimeoutSec 2).Content -eq "ok") { $ready = $true; break }
    } catch { }
    Start-Sleep -Seconds 1; Write-Host "." -NoNewline
}
Write-Host ""
if (-not $ready) {
    Write-Host "The app did not start. See .cache\streamlit.err.log" -ForegroundColor Red
    taskkill /PID $app.Id /T /F | Out-Null; exit 1
}

# 4. Share
$dns = ((tailscale status --json | ConvertFrom-Json).Self.DNSName).TrimEnd('.')
Write-Host ""
Write-Host "  The demo is live. Send this link:" -ForegroundColor Green
Write-Host "  https://$dns/" -ForegroundColor Green
if ($cfg["DEMO_PASSWORD"]) { Write-Host "  Password: (the DEMO_PASSWORD in your .env)" }
Write-Host "  Local view: http://127.0.0.1:$port/"
Write-Host "  Keep this window open. Press Ctrl+C to stop." -ForegroundColor Yellow
Write-Host ""
try {
    tailscale funnel $port
} finally {
    Write-Host "Stopping the app..."
    tailscale funnel reset 2>$null | Out-Null
    taskkill /PID $app.Id /T /F 2>$null | Out-Null
}
