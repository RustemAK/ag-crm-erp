# Локальный запуск CRM/ERP «AG DISINFECTION SERVICES» (Windows)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$nodeExe = Join-Path $env:LOCALAPPDATA "Programs\nodejs\node-v22.14.0-win-x64\node.exe"
if (-not (Test-Path $nodeExe)) {
    $nodeExe = "node"
}

Write-Host "Starting FastAPI Backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process -FilePath (Join-Path $root "backend\.venv\Scripts\uvicorn.exe") `
    -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory (Join-Path $root "backend")

Write-Host "Starting Next.js Frontend on http://localhost:3000 ..." -ForegroundColor Green
$standaloneDir = Join-Path $root "frontend\.next\standalone"
$env:PORT = "3000"
$env:HOSTNAME = "127.0.0.1"
Start-Process -FilePath $nodeExe `
    -ArgumentList (Join-Path $standaloneDir "server.js") `
    -WorkingDirectory (Join-Path $root "frontend")

Write-Host "Done! Open http://localhost:3000 (admin@ag-disinfection.kz / Admin12345!)" -ForegroundColor Cyan
