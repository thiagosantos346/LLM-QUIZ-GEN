# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Provisionamento autônomo do runtime Ollama para NVIDIA GTX 1650 (4 GB VRAM) + Core i5-11300H (16 GB RAM).
.DESCRIPTION
  1. Configura variáveis de ambiente otimizadas para 4 GB de VRAM (sessão e usuário no Windows).
  2. Verifica se o daemon Ollama já responde em http://127.0.0.1:11434; inicia apenas se estiver parado.
  3. Baixa apenas modelos ausentes em paralelo (retomando blobs parciais sem perder progresso).
     Use -ForceUpdate para atualizar modelos já instalados ou -Skip7B para pular o modelo 7B (4.7 GB).
#>
param(
    [switch]$ForceUpdate,
    [switch]$Skip7B,
    [int]$MaxParallel = 2
)

$ErrorActionPreference = "Stop"

$envVars = @{
    "OLLAMA_FLASH_ATTENTION"   = "1"
    "OLLAMA_KV_CACHE_TYPE"     = "q8_0"
    "OLLAMA_MAX_LOADED_MODELS" = "1"
    "OLLAMA_NUM_PARALLEL"      = "1"
    "OLLAMA_HOST"              = "127.0.0.1:11434"
}

Write-Host "[1/3] Aplicando variáveis de ambiente otimizadas para GTX 1650 (4 GB VRAM)..." -ForegroundColor Cyan
foreach ($entry in $envVars.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
    $currentUserVal = [Environment]::GetEnvironmentVariable($entry.Key, "User")
    if ($currentUserVal -ne $entry.Value) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "User")
    }
    Write-Host "  $($entry.Key)=$($entry.Value)"
}

$ollamaCmd = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollamaCmd) {
    $fallback = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $fallback) {
        $ollamaBin = $fallback
    } else {
        Write-Error "Ollama não encontrado no PATH nem em $fallback. Instale via https://ollama.com/download/windows"
        exit 1
    }
} else {
    $ollamaBin = $ollamaCmd.Source
}

Write-Host "[2/3] Verificando daemon Ollama em http://127.0.0.1:11434..." -ForegroundColor Cyan
$isRunning = $false
$installedNames = @()
try {
    $resp = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 2
    $isRunning = $true
    if ($resp.models) {
        $installedNames = @($resp.models | ForEach-Object { $_.name })
    }
} catch {
    $isRunning = $false
}

if (-not $isRunning) {
    Write-Host "  Ollama parado. Iniciando 'ollama serve' em segundo plano..." -ForegroundColor Yellow
    Start-Process -FilePath $ollamaBin -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $probe = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 2
            $isRunning = $true
            if ($probe.models) {
                $installedNames = @($probe.models | ForEach-Object { $_.name })
            }
            break
        } catch {
            # aguarda boot do daemon
        }
    }
    if (-not $isRunning) {
        Write-Error "Ollama não respondeu em http://127.0.0.1:11434 após inicialização."
        exit 1
    }
} else {
    Write-Host "  Ollama já está ativo em http://127.0.0.1:11434." -ForegroundColor Green
}

$models = @(
    "nomic-embed-text",
    "qwen3:4b",
    "qwen2.5vl:3b"
)
if (-not $Skip7B) {
    $models += "qwen2.5:7b"
}

function Test-ModelInstalled([string]$name, [string[]]$existing) {
    if ($existing -contains $name) { return $true }
    if (-not $name.Contains(":") -and ($existing -contains "$name`:latest")) { return $true }
    return $false
}

$pending = @()
foreach ($model in $models) {
    if (-not $ForceUpdate -and (Test-ModelInstalled $model $installedNames)) {
        Write-Host "  [OK] $model já instalado (pulando)." -ForegroundColor Green
    } else {
        $pending += $model
    }
}

Write-Host "[3/3] Provisionando modelos pendentes ($($pending.Count) de $($models.Count))..." -ForegroundColor Cyan
if ($pending.Count -eq 0) {
    Write-Host "  Todos os modelos recomendados já estão prontos na máquina!" -ForegroundColor Green
} else {
    # Ollama retoma automaticamente blobs parciais salvos em ~/.ollama/models/blobs
    $concurrency = [Math]::Max(1, $MaxParallel)
    for ($i = 0; $i -lt $pending.Count; $i += $concurrency) {
        $batch = $pending[$i..([Math]::Min($i + $concurrency - 1, $pending.Count - 1))]
        if ($batch.Count -eq 1) {
            $m = $batch[0]
            Write-Host "  -> Baixando/retomando $m..." -ForegroundColor White
            & $ollamaBin pull $m
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "Falha ao baixar $m (código $LASTEXITCODE)."
            }
        } else {
            Write-Host "  -> Baixando/retomando em paralelo: $($batch -join ', ')..." -ForegroundColor White
            $jobs = @()
            foreach ($m in $batch) {
                $jobs += Start-Job -ScriptBlock {
                    param($bin, $modelName)
                    & $bin pull $modelName 2>&1
                    if ($LASTEXITCODE -ne 0) { throw "Exit code $LASTEXITCODE" }
                } -ArgumentList $ollamaBin, $m
            }
            $jobs | Wait-Job | Out-Null
            foreach ($j in $jobs) {
                $out = Receive-Job -Job $j -ErrorAction SilentlyContinue
                if ($j.State -eq "Failed") {
                    Write-Warning "Falha em download paralelo: $($j.ChildJobs[0].JobStateInfo.Reason.Message)"
                } elseif ($out) {
                    $lastLine = ($out | Select-Object -Last 1)
                    if ($lastLine) { Write-Host "     $lastLine" -ForegroundColor DarkGray }
                }
                Remove-Job -Job $j -Force
            }
        }
    }
}

Write-Host "Provisionamento concluído! O backend já pode consumir http://127.0.0.1:11434." -ForegroundColor Green
