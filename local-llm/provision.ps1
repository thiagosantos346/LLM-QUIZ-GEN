# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Provisionamento rápido e determinístico do runtime Ollama para GTX 1650 (4 GB VRAM).
.DESCRIPTION
  1. Configura variáveis de ambiente otimizadas para NVIDIA GTX 1650 (4 GB VRAM) + i5-11300H.
  2. Verifica se o daemon Ollama responde em http://127.0.0.1:11434/api/tags (inicia apenas se parado).
  3. Garante `deepseek-r1:1.5b` (Q4_K_M, ~1.1 GB) baixado via CDN Hugging Face (curl.exe -L -C -)
     e registrado localmente via `ollama create deepseek-r1:1.5b -f ./Modelfile`.
  4. Garante `nomic-embed-text` (~274 MB) para embeddings RAG locais.
#>
param(
    [switch]$ForceRecreate
)

$ErrorActionPreference = "Stop"

$envVars = @{
    "OLLAMA_FLASH_ATTENTION"   = "1"
    "OLLAMA_KV_CACHE_TYPE"     = "q8_0"
    "OLLAMA_MAX_LOADED_MODELS" = "1"
    "OLLAMA_NUM_PARALLEL"      = "1"
    "OLLAMA_HOST"              = "127.0.0.1:11434"
}

Write-Host "[1/4] Aplicando variáveis de ambiente otimizadas para GTX 1650 (4 GB VRAM)..." -ForegroundColor Cyan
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

function Test-OllamaApi {
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -Method Get -TimeoutSec 2
        return ($null -ne $resp)
    } catch {
        return $false
    }
}

Write-Host "[2/4] Verificando daemon Ollama em http://127.0.0.1:11434/api/tags..." -ForegroundColor Cyan
if (Test-OllamaApi) {
    Write-Host "  Ollama já está ativo em http://127.0.0.1:11434." -ForegroundColor Green
} else {
    Write-Host "  Iniciando 'ollama serve' em segundo plano..." -ForegroundColor Yellow
    Start-Process -FilePath $ollamaBin -ArgumentList "serve" -WindowStyle Hidden
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-OllamaApi) {
            $ready = $true
            break
        }
    }
    if (-not $ready) {
        Write-Error "Daemon Ollama não respondeu em http://127.0.0.1:11434 após 15s."
        exit 1
    }
    Write-Host "  Daemon Ollama pronto em http://127.0.0.1:11434." -ForegroundColor Green
}

function Test-ModelInstalled([string]$modelName) {
    $listOutput = (& $ollamaBin list 2>$null | Out-String)
    $escaped = [regex]::Escape($modelName)
    return ($listOutput -match "(?m)^$escaped(?:\s|:latest\s)")
}

$modelsDir = Join-Path $PSScriptRoot "models"
$ggufFile = "DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf"
$ggufPath = Join-Path $modelsDir $ggufFile
$modelfilePath = Join-Path $modelsDir "Modelfile"
$hfUrl = "https://huggingface.co/bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF/resolve/main/DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf"

Write-Host "[3/4] Verificando modelo principal deepseek-r1:1.5b (Q4_K_M, ~1.1 GB)..." -ForegroundColor Cyan
if (-not $ForceRecreate -and (Test-ModelInstalled "deepseek-r1:1.5b")) {
    Write-Host "  [OK] deepseek-r1:1.5b já registrado no Ollama." -ForegroundColor Green
} else {
    New-Item -ItemType Directory -Path $modelsDir -Force | Out-Null
    Write-Host "  Baixando GGUF via CDN Hugging Face (com retomada automática)..." -ForegroundColor Yellow
    & curl.exe -L -C - --fail -o $ggufPath $hfUrl
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Falha ao baixar $ggufFile (código $LASTEXITCODE). Execute novamente para retomar."
        exit $LASTEXITCODE
    }

    $modelfileContent = @"
FROM ./$ggufFile
PARAMETER num_ctx 4096
PARAMETER num_thread 4
PARAMETER num_gpu -1
"@
    Set-Content -Path $modelfilePath -Value $modelfileContent -Encoding ASCII

    Write-Host "  Registrando modelo local via 'ollama create deepseek-r1:1.5b -f ./Modelfile'..." -ForegroundColor Cyan
    Push-Location $modelsDir
    try {
        & $ollamaBin create deepseek-r1:1.5b -f ./Modelfile
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Falha ao executar 'ollama create deepseek-r1:1.5b' (código $LASTEXITCODE)."
            exit $LASTEXITCODE
        }
    } finally {
        Pop-Location
    }
    Write-Host "  [OK] deepseek-r1:1.5b pronto para uso em http://127.0.0.1:11434." -ForegroundColor Green
}

Write-Host "[4/4] Verificando modelo de embeddings RAG local (nomic-embed-text, ~274 MB)..." -ForegroundColor Cyan
if (Test-ModelInstalled "nomic-embed-text") {
    Write-Host "  [OK] nomic-embed-text já instalado." -ForegroundColor Green
} else {
    & $ollamaBin pull nomic-embed-text
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Falha ao baixar nomic-embed-text (código $LASTEXITCODE). Execute novamente para retomar."
    } else {
        Write-Host "  [OK] nomic-embed-text instalado." -ForegroundColor Green
    }
}

Write-Host "Provisionamento concluído! Backend (8000) e Frontend (3000) já podem consumir http://127.0.0.1:11434." -ForegroundColor Green
