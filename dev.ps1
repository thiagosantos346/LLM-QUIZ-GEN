# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Script unificado de inicialização para Backend (FastAPI/Uvicorn) + Frontend (Next.js).
.DESCRIPTION
  1. Limpa processos zumbis (incluindo filhos multiprocessing-fork do Uvicorn) na porta 8000.
  2. Inicia Uvicorn em 0.0.0.0:8000 (--reload --reload-dir src).
  3. Valida http://127.0.0.1:8000/health E /api/v1/documents retornando HTTP 200 OK.
  4. Inicia o servidor Next.js (npm.cmd run dev) na porta 3000 e encerra toda a árvore (/T /F) ao sair.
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

function Stop-Port8000Processes {
    $listeners = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
    foreach ($conn in $listeners) {
        $ownerPid = $conn.OwningProcess
        if ($ownerPid -gt 0) {
            # Also kill orphaned uvicorn multiprocessing-fork children whose ParentProcessId is $ownerPid
            $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $ownerPid" -ErrorAction SilentlyContinue
            foreach ($child in $children) {
                Write-Host "  Encerrando processo filho zumbi na porta 8000 (PID $($child.ProcessId))..." -ForegroundColor Yellow
                & taskkill /PID $child.ProcessId /T /F 2>$null | Out-Null
            }
            Write-Host "  Encerrando processo anterior na porta 8000 (PID $ownerPid)..." -ForegroundColor Yellow
            & taskkill /PID $ownerPid /T /F 2>$null | Out-Null
        }
    }
    Start-Sleep -Milliseconds 400
}

Stop-Port8000Processes

$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
$env:EXAM_ENGINE_EMBED_URL = "http://127.0.0.1:11434/v1"
$env:EXAM_ENGINE_EMBED_MODEL = "nomic-embed-text"

Write-Host "[1/3] Iniciando Backend FastAPI em http://0.0.0.0:8000 (Ollama: deepseek-r1:1.5b + nomic-embed-text)..." -ForegroundColor Cyan
$backendProc = Start-Process `
    -FilePath $uvicornExe `
    -ArgumentList "src.presentation.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "src" `
    -WorkingDirectory $backendDir `
    -PassThru `
    -NoNewWindow

Write-Host "[2/3] Aguardando /health e /api/v1/documents responderem 200 OK..." -ForegroundColor Cyan
$healthy = $false
for ($i = 0; $i -lt 30; $i++) {
    if ($backendProc.HasExited) {
        Write-Error "Uvicorn encerrou inesperadamente com código $($backendProc.ExitCode)."
        exit 1
    }
    Start-Sleep -Milliseconds 500
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -Method Get -TimeoutSec 2
        $docs = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/documents" -Method Get -TimeoutSec 2
        if ($resp.status -eq "ok" -and $null -ne $docs) {
            $healthy = $true
            break
        }
    } catch {
        # aguardando boot
    }
}

if (-not $healthy) {
    Write-Error "Backend não respondeu em /health e /api/v1/documents dentro de 15s."
    & taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
    exit 1
}

Write-Host "  Backend saudável em http://127.0.0.1:8000 (SQLite OK + Cofre /api/v1/documents ativo)." -ForegroundColor Green
Write-Host "[3/3] Iniciando Frontend Next.js em http://localhost:3000..." -ForegroundColor Cyan

try {
    Push-Location $frontendDir
    & npm.cmd run dev
} finally {
    Pop-Location
    Write-Host "Encerrando árvore de processos do Backend FastAPI (PID $($backendProc.Id))..." -ForegroundColor Yellow
    & taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
    Stop-Port8000Processes
}
