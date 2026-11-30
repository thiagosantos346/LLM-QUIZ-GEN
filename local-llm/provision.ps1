# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Provisionamento autônomo do runtime Ollama para NVIDIA GTX 1650 (4 GB VRAM) + Core i5-11300H (16 GB RAM).
.DESCRIPTION
  1. Configura variáveis de ambiente otimizadas para 4 GB de VRAM (sessão e usuário no Windows).
  2. Verifica se o daemon Ollama já responde em http://127.0.0.1:11434; inicia apenas se estiver parado.
  3. Baixa todos os modelos ausentes via curl.exe -4 (IPv4 direto no Hugging Face CDN, retomável com -C -,
     evitando o downloader Go lento do ollama pull) e importa via 'ollama create'.
     Use -UseOllamaRegistry para usar o registry padrão, -ForceUpdate para atualizar, ou -Skip7B para pular o 7B.
#>
param(
    [switch]$ForceUpdate,
    [switch]$Skip7B,
    [switch]$UseOllamaRegistry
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

$catalog = @(
    @{
        Name  = "nomic-embed-text"
        Files = @(
            @{
                Url  = "https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF/resolve/main/nomic-embed-text-v1.5.Q8_0.gguf"
                File = "nomic-embed-text-v1.5.Q8_0.gguf"
            }
        )
    },
    @{
        Name  = "qwen2.5vl:3b"
        Files = @(
            @{
                Url  = "https://huggingface.co/unsloth/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
                File = "Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
            },
            @{
                Url  = "https://huggingface.co/unsloth/Qwen2.5-VL-3B-Instruct-GGUF/resolve/main/mmproj-F16.gguf"
                File = "Qwen2.5-VL-3B-mmproj-F16.gguf"
            }
        )
    },
    @{
        Name  = "qwen3:4b"
        Files = @(
            @{
                Url  = "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf"
                File = "Qwen3-4B-Q4_K_M.gguf"
            }
        )
    }
)
if (-not $Skip7B) {
    $catalog += @{
        Name  = "qwen2.5:7b"
        Files = @(
            @{
                Url  = "https://huggingface.co/bartowski/Qwen2.5-7B-Instruct-GGUF/resolve/main/Qwen2.5-7B-Instruct-Q4_K_M.gguf"
                File = "Qwen2.5-7B-Instruct-Q4_K_M.gguf"
            }
        )
    }
}

function Test-ModelInstalled([string]$name, [string[]]$existing) {
    if ($existing -contains $name) { return $true }
    if (-not $name.Contains(":") -and ($existing -contains "$name`:latest")) { return $true }
    return $false
}

$pending = @()
foreach ($item in $catalog) {
    if (-not $ForceUpdate -and (Test-ModelInstalled $item.Name $installedNames)) {
        Write-Host "  [OK] $($item.Name) já instalado (pulando)." -ForegroundColor Green
    } else {
        $pending += $item
    }
}

$cacheDir = Join-Path $env:USERPROFILE ".ollama\hf-cache"
if (-not (Test-Path $cacheDir)) {
    New-Item -ItemType Directory -Path $cacheDir -Force | Out-Null
}

Write-Host "[3/3] Provisionando modelos pendentes ($($pending.Count) de $($catalog.Count))..." -ForegroundColor Cyan
if ($pending.Count -eq 0) {
    Write-Host "  Todos os modelos recomendados já estão prontos na máquina!" -ForegroundColor Green
} else {
    foreach ($item in $pending) {
        $modelName = $item.Name
        if ($UseOllamaRegistry) {
            Write-Host "  -> ollama pull $modelName (registry padrão)" -ForegroundColor White
            & $ollamaBin pull $modelName
            continue
        }

        $downloadedPaths = @()
        $downloadFailed = $false
        foreach ($f in $item.Files) {
            $ggufPath = Join-Path $cacheDir $f.File
            Write-Host "  -> Baixando $($f.File) via curl.exe -4 (Hugging Face CDN, retomável)..." -ForegroundColor White
            & curl.exe -4 -L -C - --progress-bar -o $ggufPath $f.Url
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "Falha no download de $($f.File) (código $LASTEXITCODE). Execute novamente para retomar."
                $downloadFailed = $true
                break
            }
            $downloadedPaths += $ggufPath
        }
        if ($downloadFailed) { continue }

        $modelfilePath = Join-Path $cacheDir "$($modelName -replace '[:/\\]', '_').Modelfile"
        $fromLines = ($downloadedPaths | ForEach-Object { "FROM $_" }) -join "`n"
        "$fromLines`nPARAMETER num_ctx 4096" | Set-Content -Path $modelfilePath -Encoding UTF8

        Write-Host "  -> Importando $modelName no Ollama..." -ForegroundColor Cyan
        & $ollamaBin create $modelName -f $modelfilePath
        if ($LASTEXITCODE -eq 0) {
            Remove-Item -Path $downloadedPaths -Force -ErrorAction SilentlyContinue
            Remove-Item -Path $modelfilePath -Force -ErrorAction SilentlyContinue
            Write-Host "  [OK] $modelName pronto na máquina!" -ForegroundColor Green
        } else {
            Write-Warning "Falha ao importar $modelName via Modelfile."
        }
    }
}

Write-Host "Provisionamento concluído! O backend já pode consumir http://127.0.0.1:11434." -ForegroundColor Green
