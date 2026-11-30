# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Provisionamento autônomo do runtime Ollama para NVIDIA GTX 1650 (4 GB VRAM) + Core i5-11300H (16 GB RAM).
.DESCRIPTION
  1. Configura variáveis de ambiente otimizadas para 4 GB de VRAM (sessão e usuário no Windows).
  2. Verifica se o daemon Ollama já responde em http://127.0.0.1:11434; inicia apenas se estiver parado.
  3. Baixa/atualiza (ollama pull) os 4 modelos recomendados para o pipeline.
#>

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
    [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "User")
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
try {
    $resp = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 2 -UseBasicParsing
    if ($resp.StatusCode -eq 200) {
        $isRunning = $true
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
            $probe = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 2 -UseBasicParsing
            if ($probe.StatusCode -eq 200) {
                $isRunning = $true
                break
            }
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
    "qwen2.5vl:3b",
    "qwen2.5:7b"
)

Write-Host "[3/3] Provisionando / atualizando modelos recomendados..." -ForegroundColor Cyan
foreach ($model in $models) {
    Write-Host "  -> ollama pull $model" -ForegroundColor White
    & $ollamaBin pull $model
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Falha ao baixar $model (código $LASTEXITCODE)."
    }
}

Write-Host "Provisionamento concluído! O backend já pode consumir http://127.0.0.1:11434." -ForegroundColor Green
