# SPDX-License-Identifier: AGPL-3.0-only
# Script auxiliar para iniciar o Ollama otimizado para GTX 1650 (4 GB VRAM) + i5-11300H + 16 GB RAM

$ErrorActionPreference = "Stop"

$env:OLLAMA_FLASH_ATTENTION = "1"
$env:OLLAMA_KV_CACHE_TYPE = "q8_0"
$env:OLLAMA_MAX_LOADED_MODELS = "1"
$env:OLLAMA_NUM_PARALLEL = "1"
$env:OLLAMA_HOST = "127.0.0.1:11434"

Write-Host "Iniciando Ollama otimizado para GTX 1650 (4 GB VRAM)..." -ForegroundColor Cyan
Write-Host "  OLLAMA_FLASH_ATTENTION=$env:OLLAMA_FLASH_ATTENTION"
Write-Host "  OLLAMA_KV_CACHE_TYPE=$env:OLLAMA_KV_CACHE_TYPE"
Write-Host "  OLLAMA_MAX_LOADED_MODELS=$env:OLLAMA_MAX_LOADED_MODELS"
Write-Host "  OLLAMA_NUM_PARALLEL=$env:OLLAMA_NUM_PARALLEL"
Write-Host "  OLLAMA_HOST=$env:OLLAMA_HOST"

$ollamaCmd = Get-Command ollama -ErrorAction SilentlyContinue
if (-not $ollamaCmd) {
    $fallback = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $fallback) {
        $ollamaCmd = $fallback
    } else {
        Write-Error "Ollama nao encontrado no PATH nem em $fallback."
        exit 1
    }
} else {
    $ollamaCmd = $ollamaCmd.Source
}

& $ollamaCmd serve
