# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Provisionamento rápido e determinístico do runtime Ollama para GTX 1650 (4 GB VRAM) via Hugging Face CLI (`hf download`).
.DESCRIPTION
  1. Configura variáveis de ambiente otimizadas para NVIDIA GTX 1650 (4 GB VRAM) + i5-11300H.
  2. Verifica se o daemon Ollama responde em http://127.0.0.1:11434/api/tags (inicia apenas se parado).
  3. Garante `huggingface_hub` (`hf`) na `.venv`, baixa `DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf`
     via `hf download` para `local-llm/models/` e registra com `ollama create deepseek-r1:1.5b -f ./Modelfile`.
  4. Garante `nomic-embed-text` (~274 MB) para embeddings RAG locais.
#>
param(
    [switch]$ForceRecreate,
    [string]$HfToken = "",
    [switch]$Login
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

function Resolve-PythonBin {
    $repoRoot = Split-Path -Parent $PSScriptRoot
    $venvPy = Join-Path $repoRoot "backend\.venv\Scripts\python.exe"
    if (Test-Path $venvPy) {
        return $venvPy
    }
    $sysPy = Get-Command python -ErrorAction SilentlyContinue
    if ($sysPy) {
        return $sysPy.Source
    }
    Write-Error "Python não encontrado em $venvPy nem no PATH."
    exit 1
}

function Resolve-HfCli([string]$pythonBin) {
    $scriptsDir = Split-Path -Parent $pythonBin
    $venvHf = Join-Path $scriptsDir "hf.exe"
    if (Test-Path $venvHf) {
        return $venvHf
    }
    $sysHf = Get-Command hf -ErrorAction SilentlyContinue
    if ($sysHf) {
        return $sysHf.Source
    }
    return $null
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
$modelfilePath = Join-Path $modelsDir "Modelfile"
$minValidBytes = 1000000000
$hfRepoId = "bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF"
$hfFileName = "DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf"

Write-Host "[3/4] Verificando modelo principal deepseek-r1:1.5b (Q4_K_M, ~1.1 GB via hf CLI)..." -ForegroundColor Cyan
if (-not $ForceRecreate -and (Test-ModelInstalled "deepseek-r1:1.5b")) {
    Write-Host "  [OK] deepseek-r1:1.5b já registrado no Ollama." -ForegroundColor Green
} else {
    New-Item -ItemType Directory -Path $modelsDir -Force | Out-Null

    # Remove arquivos .gguf incompletos/corrompidos (< 1 GB)
    $partialGgufs = Get-ChildItem -Path $modelsDir -Filter "*.gguf" -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Length -lt $minValidBytes }
    foreach ($stale in $partialGgufs) {
        Write-Host "  Removendo parcial incompleto: $($stale.Name) ($([math]::Round($stale.Length / 1MB, 1)) MB)" -ForegroundColor Yellow
        Remove-Item -Path $stale.FullName -Force
    }

    $existingValid = Get-ChildItem -Path $modelsDir -Filter "*Q4_K_M.gguf" -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Length -ge $minValidBytes } |
        Select-Object -First 1

    if (-not $existingValid) {
        $pythonBin = Resolve-PythonBin
        $hfBin = Resolve-HfCli $pythonBin

        if (-not $hfBin) {
            Write-Host "  Instalando/atualizando 'huggingface_hub' (CLI hf)..." -ForegroundColor Yellow
            & $pythonBin -m pip install -U -q huggingface_hub
            if ($LASTEXITCODE -ne 0) {
                Write-Error "Falha ao instalar 'huggingface_hub' via pip (código $LASTEXITCODE)."
                exit $LASTEXITCODE
            }
            $hfBin = Resolve-HfCli $pythonBin
        }

        if (-not $hfBin) {
            Write-Error "CLI 'hf' não encontrada após instalar 'huggingface_hub'."
            exit 1
        }

        if ($HfToken) {
            $env:HF_TOKEN = $HfToken
        }
        if ($Login) {
            Write-Host "  Autenticando no Hugging Face CLI (hf auth login)..." -ForegroundColor Cyan
            & $hfBin auth login
            if ($LASTEXITCODE -ne 0) {
                Write-Error "Falha na autenticação via 'hf auth login' (código $LASTEXITCODE)."
                exit $LASTEXITCODE
            }
        } elseif (-not $env:HF_TOKEN) {
            & $hfBin auth whoami 2>$null | Out-Null
            if ($LASTEXITCODE -ne 0) {
                Write-Warning "Sessão Hugging Face não autenticada (downloads anônimos podem sofrer throttling)."
                Write-Host "  Dica: autentique uma vez com:  & `"$hfBin`" auth login" -ForegroundColor Yellow
                Write-Host "  Ou passe o token:              .\local-llm\provision.ps1 -HfToken hf_SEU_TOKEN" -ForegroundColor Yellow
            } else {
                Write-Host "  [OK] Sessão Hugging Face autenticada detectada." -ForegroundColor Green
            }
        } else {
            Write-Host "  [OK] Autenticação Hugging Face ativa via HF_TOKEN." -ForegroundColor Green
        }

        Write-Host "  Executando: hf download $hfRepoId $hfFileName --local-dir $modelsDir" -ForegroundColor Yellow
        & $hfBin download $hfRepoId $hfFileName --local-dir $modelsDir
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Falha ao baixar $hfFileName via 'hf download' (código $LASTEXITCODE). Execute novamente para retomar."
            exit $LASTEXITCODE
        }

        $existingValid = Get-ChildItem -Path $modelsDir -Filter "*Q4_K_M.gguf" -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Length -ge $minValidBytes } |
            Select-Object -First 1
    }

    if (-not $existingValid) {
        Write-Error "Nenhum arquivo *Q4_K_M.gguf válido (>= 1 GB) encontrado em $modelsDir após o download."
        exit 1
    }

    $ggufFileName = $existingValid.Name
    $modelfileContent = @"
FROM ./$ggufFileName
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
