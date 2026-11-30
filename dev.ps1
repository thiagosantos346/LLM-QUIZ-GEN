# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Script unificado de inicialização para Backend (FastAPI/Uvicorn) + Frontend (Next.js).
.DESCRIPTION
  1. Inicia Uvicorn em 0.0.0.0:8000 (dual-stack acessível via 127.0.0.1 e localhost).
  2. Aguarda http://127.0.0.1:8000/health retornar HTTP 200 OK (exibindo erro se o Python falhar).
  3. Inicia o servidor Next.js (npm.cmd run dev) na porta 3000.
#>

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$uvicornExe = Join-Path $backendDir ".venv\Scripts\uvicorn.exe"

if (-not (Test-Path $uvicornExe)) {
    Write-Error "Ambiente virtual do backend não encontrado em $uvicornExe."
    exit 1
}

Write-Host "[1/3] Iniciando Backend FastAPI em http://0.0.0.0:8000..." -ForegroundColor Cyan
$backendProc = Start-Process `
    -FilePath $uvicornExe `
    -ArgumentList "src.presentation.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload" `
    -WorkingDirectory $backendDir `
    -PassThru `
    -NoNewWindow

Write-Host "[2/3] Aguardando http://127.0.0.1:8000/health responder 200 OK..." -ForegroundColor Cyan
$healthy = $false
for ($i = 0; $i -lt 30; $i++) {
    if ($backendProc.HasExited) {
        Write-Error "Uvicorn encerrou inesperadamente com código $($backendProc.ExitCode)."
        exit 1
    }
    Start-Sleep -Milliseconds 500
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -Method Get -TimeoutSec 2
        if ($resp.status -eq "ok") {
            $healthy = $true
            break
        }
    } catch {
        # aguardando boot
    }
}

if (-not $healthy) {
    Write-Error "Backend não respondeu em http://127.0.0.1:8000/health dentro de 15s."
    if (-not $backendProc.HasExited) { $backendProc.Kill() }
    exit 1
}

Write-Host "  Backend saudável em http://127.0.0.1:8000 (SQLite OK)." -ForegroundColor Green
Write-Host "[3/3] Iniciando Frontend Next.js em http://localhost:3000..." -ForegroundColor Cyan

try {
    Push-Location $frontendDir
    & npm.cmd run dev
} finally {
    Pop-Location
    if (-not $backendProc.HasExited) {
        Write-Host "Encerrando Backend FastAPI..." -ForegroundColor Yellow
        $backendProc.Kill()
    }
}
