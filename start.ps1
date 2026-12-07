# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Bootstrap unificado para os 3 serviços do LLM-QUIZ-GEN:
  1. Servidor LLM Local (Ollama em http://127.0.0.1:11434)
  2. Backend FastAPI/Uvicorn (http://127.0.0.1:8000)
  3. Frontend Next.js (http://localhost:3000)

.EXAMPLES
  powershell -ExecutionPolicy Bypass -File .\start.ps1
  powershell -ExecutionPolicy Bypass -File .\start.ps1 -Status
  powershell -ExecutionPolicy Bypass -File .\start.ps1 -Stop
  powershell -ExecutionPolicy Bypass -File .\start.ps1 -Stop -IncludeLlm
  powershell -ExecutionPolicy Bypass -File .\start.ps1 -Provision
#>
param(
    [switch]$Status,
    [switch]$Stop,
    [switch]$IncludeLlm,
    [switch]$Provision
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backendDir = Join-Path $root "backend"
$frontendDir = Join-Path $root "frontend"
$provisionScript = Join-Path $root "local-llm\provision.ps1"
$uvicornExe = Join-Path $backendDir ".venv\Scripts\uvicorn.exe"

function Stop-PortTree([int]$port, [string]$label) {
    $listeners = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $listeners) { return }
    $killed = @()
    foreach ($conn in $listeners) {
        $ownerPid = $conn.OwningProcess
        if ($ownerPid -le 0 -or $killed -contains $ownerPid) { continue }
        $killed += $ownerPid

        # Mata filhos órfãos (ex.: uvicorn --reload multiprocessing-fork)
        $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $ownerPid" -ErrorAction SilentlyContinue
        foreach ($child in $children) {
            Write-Host "  Encerrando filho zumbi de $label (PID $($child.ProcessId))..." -ForegroundColor Yellow
            & taskkill /PID $child.ProcessId /T /F 2>$null | Out-Null
        }
        Write-Host "  Encerrando $label na porta $port (PID $ownerPid)..." -ForegroundColor Yellow
        & taskkill /PID $ownerPid /T /F 2>$null | Out-Null
    }
    Start-Sleep -Milliseconds 350
}

function Resolve-OllamaBin {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $fallback = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $fallback) { return $fallback }
    return $null
}

function Test-Ollama {
    try {
        $r = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 2
        return $r
    } catch {
        return $null
    }
}

function Test-Backend {
    try {
        $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -Method Get -TimeoutSec 2
        $d = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/documents" -Method Get -TimeoutSec 2
        return ($h.status -eq "ok" -and $null -ne $d)
    } catch {
        return $false
    }
}

function Test-Frontend {
    try {
        $r = Invoke-RestMethod -Uri "http://localhost:3000/health" -Method Get -TimeoutSec 2
        return ($r.status -eq "ok")
    } catch {
        return $false
    }
}

function Show-Status {
    Write-Host "`n=== Status dos Serviços LLM-QUIZ-GEN ===" -ForegroundColor Cyan
    $ollama = Test-Ollama
    if ($ollama) {
        $models = ($ollama.models.name -join ", ")
        Write-Host "  [ONLINE ] LLM Server (11434) -> http://127.0.0.1:11434  | Modelos: $models" -ForegroundColor Green
    } else {
        Write-Host "  [OFFLINE] LLM Server (11434) -> http://127.0.0.1:11434" -ForegroundColor Red
    }

    if (Test-Backend) {
        Write-Host "  [ONLINE ] Backend    (8000)  -> http://127.0.0.1:8000   | /health + /api/v1/documents OK" -ForegroundColor Green
    } else {
        Write-Host "  [OFFLINE] Backend    (8000)  -> http://127.0.0.1:8000" -ForegroundColor Red
    }

    if (Test-Frontend) {
        Write-Host "  [ONLINE ] Frontend   (3000)  -> http://localhost:3000   | Proxy /health OK" -ForegroundColor Green
    } else {
        Write-Host "  [OFFLINE] Frontend   (3000)  -> http://localhost:3000" -ForegroundColor Red
    }
    Write-Host ""
}

if ($Status) {
    Show-Status
    exit 0
}

if ($Stop) {
    Write-Host "Encerrando serviços do LLM-QUIZ-GEN..." -ForegroundColor Yellow
    Stop-PortTree 3000 "Frontend Next.js"
    Stop-PortTree 8000 "Backend FastAPI"
    if ($IncludeLlm) {
        Stop-PortTree 11434 "Ollama LLM Server"
    }
    Show-Status
    exit 0
}

if (-not (Test-Path $uvicornExe)) {
    Write-Error "Ambiente virtual do backend não encontrado em $uvicornExe."
    exit 1
}

# ==============================================================================
# 1/3 — SERVIDOR LLM LOCAL (OLLAMA :11434)
# ==============================================================================
Write-Host "[1/3] Preparando Servidor LLM Local (Ollama :11434)..." -ForegroundColor Cyan
$ollamaEnv = @{
    "OLLAMA_FLASH_ATTENTION"   = "1"
    "OLLAMA_KV_CACHE_TYPE"     = "q8_0"
    "OLLAMA_MAX_LOADED_MODELS" = "1"
    "OLLAMA_NUM_PARALLEL"      = "1"
    "OLLAMA_HOST"              = "127.0.0.1:11434"
}
foreach ($kv in $ollamaEnv.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($kv.Key, $kv.Value, "Process")
}

$ollamaTags = Test-Ollama
if (-not $ollamaTags) {
    $ollamaBin = Resolve-OllamaBin
    if ($ollamaBin) {
        Write-Host "  Iniciando 'ollama serve' em segundo plano..." -ForegroundColor Yellow
        Start-Process -FilePath $ollamaBin -ArgumentList "serve" -WindowStyle Hidden
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Milliseconds 500
            $ollamaTags = Test-Ollama
            if ($ollamaTags) { break }
        }
    } else {
        Write-Warning "Ollama não encontrado. O sistema subirá em modo offline para LLM local."
    }
}

if ($ollamaTags) {
    $installedNames = @($ollamaTags.models.name)
    $hasDeepSeek = $installedNames -contains "deepseek-r1:1.5b"
    $hasNomic = ($installedNames | Where-Object { $_ -like "nomic-embed-text*" }).Count -gt 0
    Write-Host "  Ollama ONLINE em http://127.0.0.1:11434 (modelos: $($installedNames -join ', '))" -ForegroundColor Green
    if ($Provision -and (-not $hasDeepSeek -or -not $hasNomic) -and (Test-Path $provisionScript)) {
        Write-Host "  Executando provisionamento de modelos ausentes..." -ForegroundColor Yellow
        & powershell -ExecutionPolicy Bypass -File $provisionScript
    } elseif (-not $hasDeepSeek -or -not $hasNomic) {
        Write-Warning "Modelo(s) oficial(is) ausente(s). Rode .\local-llm\provision.ps1 ou use .\start.ps1 -Provision."
    }
} else {
    Write-Warning "Ollama não respondeu em http://127.0.0.1:11434 (continuando boot do backend/frontend)."
}

# ==============================================================================
# 2/3 — BACKEND FASTAPI/UVICORN (:8000)
# ==============================================================================
Write-Host "[2/3] Iniciando Backend FastAPI em http://0.0.0.0:8000..." -ForegroundColor Cyan
Stop-PortTree 8000 "Backend FastAPI"
Stop-PortTree 3000 "Frontend Next.js"

$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
$env:EXAM_ENGINE_EMBED_URL = "http://127.0.0.1:11434/v1"
$env:EXAM_ENGINE_EMBED_MODEL = "nomic-embed-text"

$backendProc = Start-Process `
    -FilePath $uvicornExe `
    -ArgumentList "src.presentation.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "src" `
    -WorkingDirectory $backendDir `
    -PassThru `
    -NoNewWindow

$backendReady = $false
for ($i = 0; $i -lt 90; $i++) {
    if ($backendProc.HasExited) {
        Write-Error "Backend encerrou inesperadamente (código $($backendProc.ExitCode))."
        exit 1
    }
    Start-Sleep -Milliseconds 500
    if (Test-Backend) {
        $backendReady = $true
        break
    }
}

if (-not $backendReady) {
    Write-Error "Backend não respondeu em /health e /api/v1/documents dentro de 45s."
    & taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
    exit 1
}
Write-Host "  Backend ONLINE em http://127.0.0.1:8000 (/health + /api/v1/documents OK)." -ForegroundColor Green

# ==============================================================================
# 3/3 — FRONTEND NEXT.JS (:3000)
# ==============================================================================
Write-Host "[3/3] Iniciando Frontend Next.js em http://localhost:3000..." -ForegroundColor Cyan
Write-Host "  Pressione Ctrl+C para encerrar Frontend e Backend com segurança (sem processos zumbis)." -ForegroundColor DarkGray

try {
    Push-Location $frontendDir
    & npm.cmd run dev
} finally {
    Pop-Location
    Write-Host "`nEncerrando serviços (Backend + Frontend)..." -ForegroundColor Yellow
    & taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
    Stop-PortTree 8000 "Backend FastAPI"
    Stop-PortTree 3000 "Frontend Next.js"
    Write-Host "Serviços encerrados com segurança." -ForegroundColor Green
}
