# Single-command local launcher (for optional local dev — production runs all-in-one on Vercel)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

$backendExe = Join-Path $root "backend\.venv\Scripts\uvicorn.exe"
if (-not (Test-Path $backendExe)) {
    throw "Missing $backendExe. Create backend\.venv and install backend\requirements.txt first."
}

Write-Host "Starting MarginRadar FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$backendProc = Start-Process -FilePath $backendExe -ArgumentList "app.main:app", "--port", "8000" -WorkingDirectory (Join-Path $root "backend") -PassThru

Write-Host "Starting MarginRadar Next.js frontend on http://localhost:3000 ..." -ForegroundColor Cyan
$frontendProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory (Join-Path $root "frontend") -PassThru

Start-Sleep -Seconds 3
Start-Process "http://localhost:3000"

Write-Host "MarginRadar is running. Press Ctrl+C or Enter to stop both servers." -ForegroundColor Green
try {
    Read-Host | Out-Null
} finally {
    if ($frontendProc -and -not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue }
    if ($backendProc -and -not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue }
}
