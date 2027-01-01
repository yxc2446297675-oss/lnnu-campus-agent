# One-click launcher for Smart Campus Guidance System (Ollama + FastAPI)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$env:OLLAMA_MODELS = "D:\yxc18\ollama_models"
$ollamaExe = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"

Write-Host "[1/2] Checking local Ollama service..." -ForegroundColor Cyan
$ollamaUp = $false
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -UseBasicParsing -TimeoutSec 2
    if ($r.StatusCode -eq 200) { $ollamaUp = $true }
} catch {}

if (-not $ollamaUp) {
    if (-not (Test-Path $ollamaExe)) {
        Write-Host "ERROR: Ollama not found at $ollamaExe" -ForegroundColor Red
        exit 1
    }
    Write-Host "Starting Ollama with OLLAMA_MODELS=$env:OLLAMA_MODELS ..." -ForegroundColor Yellow
    Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

Write-Host "[2/2] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Write-Host "  - Demo Page : http://127.0.0.1:8000/" -ForegroundColor Green
Write-Host "  - API Docs  : http://127.0.0.1:8000/docs" -ForegroundColor Green
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
