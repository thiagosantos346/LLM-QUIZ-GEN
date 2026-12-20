# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Provisionamento plug-and-play do servidor Ollama local (Windows) com Gemma 4 E2B (PT-BR) + nomic-embed-text.
.DESCRIPTION
  1. Configura variáveis de ambiente otimizadas para GPUs de 4 GB+ VRAM (ou CPU).
  2. Verifica se o servidor Ollama responde em http://127.0.0.1:11434/api/tags (inicia automaticamente se parado).
  3. Baixa `gemma4:e2b` (modelo principal PT-BR) e `nomic-embed-text` (embeddings RAG) direto do Registry oficial do Ollama.
#>
param(
    [string]$Model = "gemma4:e2b",
    [string]$EmbedModel = "nomic-embed-text"
)

$ErrorActionPreference = "Stop"

$envVars = @{
    "OLLAMA_FLASH_ATTENTION"   = "1"
    "OLLAMA_KV_CACHE_TYPE"     = "q8_0"
    "OLLAMA_MAX_LOADED_MODELS" = "1"
    "OLLAMA_NUM_PARALLEL"      = "1"
    "OLLAMA_HOST"              = "127.0.0.1:11434"
}

Write-Host "[1/3] Aplicando variáveis de ambiente do Ollama..." -ForegroundColor Cyan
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
        Write-Error "Ollama não encontrado. Instale em https://ollama.com/download/windows e rode este script novamente."
        exit 1
    }
} else {
    $ollamaBin = $ollamaCmd.Source
}

Write-Host "`n[2/3] Verificando servidor Ollama em http://127.0.0.1:11434..." -ForegroundColor Cyan
$running = $false
try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
    $running = $true
} catch {
    $running = $false
}

if (-not $running) {
    Write-Host "  Iniciando daemon 'ollama serve' em segundo plano..." -ForegroundColor Yellow
    Start-Process -FilePath $ollamaBin -ArgumentList "serve" -WindowStyle Hidden
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
            $running = $true
            break
        } catch {
            # aguarda boot
        }
    }
    if (-not $running) {
        Write-Error "Servidor Ollama não respondeu em http://127.0.0.1:11434 após 10s."
        exit 1
    }
}
Write-Host "  Ollama ONLINE!" -ForegroundColor Green

Write-Host "`n[3/3] Garantindo modelos oficiais ($Model e $EmbedModel)..." -ForegroundColor Cyan
$installed = & $ollamaBin list | Out-String
foreach ($m in @($Model, $EmbedModel)) {
    if ($installed -match [regex]::Escape($m)) {
        Write-Host "  [OK] $m já instalado." -ForegroundColor Green
    } else {
        Write-Host "  [PULL] Baixando $m do registry oficial do Ollama..." -ForegroundColor Yellow
        & $ollamaBin pull $m
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Falha ao baixar o modelo $m."
            exit 1
        }
    }
}

Write-Host "`nProvisionamento concluído! Inicie a aplicação com .\start.ps1" -ForegroundColor Green
