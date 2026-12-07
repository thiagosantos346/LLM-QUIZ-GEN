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
# 2/3 & 3/3 — SUPERVISOR COM HOT-RELOAD ISOLADO E AUTO-RESTART (BACK + FRONT)
# ==============================================================================
$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
$env:EXAM_ENGINE_EMBED_URL = "http://127.0.0.1:11434/v1"
$env:EXAM_ENGINE_EMBED_MODEL = "nomic-embed-text"

function Get-DirFingerprint([string]$dir, [string[]]$patterns) {
    if (-not (Test-Path $dir)) { return "" }
    $items = foreach ($pat in $patterns) {
        Get-ChildItem -Path $dir -Recurse -Filter $pat -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -notmatch "\\(\.venv|__pycache__|node_modules|\.next|\.git)\\" }
    }
    $lines = $items | Sort-Object FullName | ForEach-Object {
        "$($_.FullName)|$($_.LastWriteTimeUtc.Ticks)|$($_.Length)"
    }
    return ($lines -join "`n")
}

function Get-FilesFingerprint([string[]]$paths) {
    $lines = foreach ($p in $paths) {
        if (Test-Path $p) {
            $f = Get-Item $p -ErrorAction SilentlyContinue
            if ($f) { "$($f.FullName)|$($f.LastWriteTimeUtc.Ticks)|$($f.Length)" }
        }
    }
    return ($lines -join "`n")
}

function Start-BackendProc {
    Stop-PortTree 8000 "Backend FastAPI"
    $proc = Start-Process `
        -FilePath $uvicornExe `
        -ArgumentList "src.presentation.main:app", "--host", "0.0.0.0", "--port", "8000" `
        -WorkingDirectory $backendDir `
        -PassThru `
        -NoNewWindow

    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        if ($proc.HasExited) {
            Write-Host "  [BACKEND] Encerrou durante boot (código $($proc.ExitCode))." -ForegroundColor Red
            return $proc
        }
        Start-Sleep -Milliseconds 500
        if (Test-Backend) {
            $ready = $true
            break
        }
    }
    if ($ready) {
        Write-Host "  [BACKEND] ONLINE em http://127.0.0.1:8000 (PID $($proc.Id))" -ForegroundColor Green
    } else {
        Write-Host "  [BACKEND] Timeout de 45s aguardando /health — reiniciando..." -ForegroundColor Red
        & taskkill /PID $proc.Id /T /F 2>$null | Out-Null
    }
    return $proc
}

function Start-FrontendProc {
    Stop-PortTree 3000 "Frontend Next.js"
    $proc = Start-Process `
        -FilePath "cmd.exe" `
        -ArgumentList "/c", "npm.cmd", "run", "dev" `
        -WorkingDirectory $frontendDir `
        -PassThru `
        -NoNewWindow

    for ($i = 0; $i -lt 40; $i++) {
        if ($proc.HasExited) {
            Write-Host "  [FRONTEND] Encerrou durante boot (código $($proc.ExitCode))." -ForegroundColor Red
            return $proc
        }
        Start-Sleep -Milliseconds 500
        if (Test-Frontend) {
            Write-Host "  [FRONTEND] ONLINE em http://localhost:3000 (PID $($proc.Id), HMR ativo)" -ForegroundColor Green
            return $proc
        }
    }
    Write-Host "  [FRONTEND] Iniciado (PID $($proc.Id)) — aguardando compilação inicial em http://localhost:3000" -ForegroundColor Yellow
    return $proc
}

Write-Host "[2/3] Iniciando Backend FastAPI em http://0.0.0.0:8000..." -ForegroundColor Cyan
$backendProc = Start-BackendProc

Write-Host "[3/3] Iniciando Frontend Next.js em http://localhost:3000..." -ForegroundColor Cyan
$frontendProc = Start-FrontendProc

$backendSrcDir = Join-Path $backendDir "src"
$frontendConfigFiles = @(
    (Join-Path $frontendDir "next.config.ts"),
    (Join-Path $frontendDir "next.config.mjs"),
    (Join-Path $frontendDir "next.config.js"),
    (Join-Path $frontendDir "package.json")
)

$lastBackendFp = Get-DirFingerprint $backendSrcDir @("*.py", "*.sql")
$lastFrontendCfgFp = Get-FilesFingerprint $frontendConfigFiles
$tick = 0

Write-Host "`n[SUPERVISOR] Ativo! Hot-reload isolado + auto-restart em caso de falha." -ForegroundColor Cyan
Write-Host "  - Backend  (backend/src/*.py,*.sql) -> reinicia APENAS o Backend" -ForegroundColor DarkGray
Write-Host "  - Frontend (frontend/src/**)        -> Fast Refresh nativo (HMR); config -> reinicia APENAS o Frontend" -ForegroundColor DarkGray
Write-Host "  - Crash/queda de qualquer serviço   -> reinício automático isolado" -ForegroundColor DarkGray
Write-Host "  - Pressione Ctrl+C para encerrar com segurança.`n" -ForegroundColor DarkGray

try {
    while ($true) {
        Start-Sleep -Seconds 1
        $tick += 1

        # 1. Auto-heal: Backend crashed
        if ($null -eq $backendProc -or $backendProc.HasExited) {
            $code = if ($backendProc) { $backendProc.ExitCode } else { -1 }
            Write-Host "`n[AUTO-HEAL] Backend caiu (código $code). Reiniciando APENAS o Backend em 2s..." -ForegroundColor Yellow
            Start-Sleep -Seconds 2
            $backendProc = Start-BackendProc
            $lastBackendFp = Get-DirFingerprint $backendSrcDir @("*.py", "*.sql")
            continue
        }

        # 2. Auto-heal: Frontend crashed
        if ($null -eq $frontendProc -or $frontendProc.HasExited) {
            $code = if ($frontendProc) { $frontendProc.ExitCode } else { -1 }
            Write-Host "`n[AUTO-HEAL] Frontend caiu (código $code). Reiniciando APENAS o Frontend em 2s..." -ForegroundColor Yellow
            Start-Sleep -Seconds 2
            $frontendProc = Start-FrontendProc
            $lastFrontendCfgFp = Get-FilesFingerprint $frontendConfigFiles
            continue
        }

        # 3. Isolated Hot-Reload: Backend code changed (debounced 1.2s)
        $curBackendFp = Get-DirFingerprint $backendSrcDir @("*.py", "*.sql")
        if ($curBackendFp -ne $lastBackendFp) {
            Start-Sleep -Milliseconds 1200
            $lastBackendFp = Get-DirFingerprint $backendSrcDir @("*.py", "*.sql")
            Write-Host "`n[HOT-RELOAD] Alteração em backend/src detectada — reiniciando APENAS o Backend..." -ForegroundColor Cyan
            if ($backendProc -and -not $backendProc.HasExited) {
                & taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
            }
            $backendProc = Start-BackendProc
        }

        # 4. Isolated Hot-Reload: Frontend config/package.json changed (src/** uses native Next.js HMR)
        $curFrontendCfgFp = Get-FilesFingerprint $frontendConfigFiles
        if ($curFrontendCfgFp -ne $lastFrontendCfgFp) {
            Start-Sleep -Milliseconds 1200
            $lastFrontendCfgFp = Get-FilesFingerprint $frontendConfigFiles
            Write-Host "`n[HOT-RELOAD] Alteração em config do Frontend detectada — reiniciando APENAS o Frontend..." -ForegroundColor Cyan
            if ($frontendProc -and -not $frontendProc.HasExited) {
                & taskkill /PID $frontendProc.Id /T /F 2>$null | Out-Null
            }
            $frontendProc = Start-FrontendProc
        }

        # 5. Periodic Ollama health check (every 20s)
        if (($tick % 20) -eq 0) {
            if (-not (Test-Ollama)) {
                $ollamaBin = Resolve-OllamaBin
                if ($ollamaBin) {
                    Write-Host "`n[AUTO-HEAL] Ollama ficou offline — reiniciando 'ollama serve'..." -ForegroundColor Yellow
                    Start-Process -FilePath $ollamaBin -ArgumentList "serve" -WindowStyle Hidden
                }
            }
        }
    }
} finally {
    Write-Host "`nEncerrando serviços (Backend + Frontend)..." -ForegroundColor Yellow
    if ($backendProc -and -not $backendProc.HasExited) {
        & taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
    }
    if ($frontendProc -and -not $frontendProc.HasExited) {
        & taskkill /PID $frontendProc.Id /T /F 2>$null | Out-Null
    }
    Stop-PortTree 8000 "Backend FastAPI"
    Stop-PortTree 3000 "Frontend Next.js"
    Write-Host "Serviços encerrados com segurança." -ForegroundColor Green
}
