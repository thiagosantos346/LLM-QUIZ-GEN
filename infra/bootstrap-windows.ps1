# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Zero-touch Infrastructure-as-Code (IaC) bootstrap para Windows.
  Instala/atualiza o Docker Desktop via winget, inicia o daemon, gera .env com chave segura,
  sobe Ollama + baixa gemma4:e2b + nomic-embed-text + Backend + Frontend via Docker Compose.
.EXAMPLES
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -UpgradeDocker
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -Gpu -StopLocal
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -Cloud
#>
param(
    [switch]$Gpu,
    [switch]$Cloud,
    [switch]$UpgradeDocker,
    [switch]$StopLocal
)

$ErrorActionPreference = "Stop"
$scriptDir = $PSScriptRoot
$repoRoot = Split-Path -Parent $scriptDir
Set-Location $repoRoot

# 1. Load declarative IaC versions
$versions = @{}
$versionsFile = Join-Path $scriptDir "versions.env"
if (Test-Path $versionsFile) {
    foreach ($line in Get-Content $versionsFile) {
        if ($line -match '^\s*([A-Z0-9_]+)=(.*)$') {
            $versions[$matches[1]] = $matches[2].Trim()
        }
    }
}

function Resolve-DockerBin {
    $cmd = Get-Command docker -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $fallback = "C:\Program Files\Docker\Docker\resources\bin\docker.exe"
    if (Test-Path $fallback) { return $fallback }
    return $null
}

# 2. Ensure WSL2 + Virtual Machine Platform (required by Docker Desktop on Windows)
Write-Host "[IaC 0/5] Verificando pré-requisitos WSL2 / Virtual Machine Platform..." -ForegroundColor Cyan
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$wslStatus = (& wsl --status 2>&1 | Out-String)
$wslExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap

if ($wslExit -ne 0 -or $wslStatus -match "Virtual Machine Platform|not enabled|não está habilitado") {
    Write-Host "  Habilitando VirtualMachinePlatform e Microsoft-Windows-Subsystem-Linux (requer UAC)..." -ForegroundColor Yellow
    $enableCmd = "Enable-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform -All -NoRestart; Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Windows-Subsystem-Linux -All -NoRestart; wsl --set-default-version 2"
    Start-Process powershell -Verb RunAs -Wait -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $enableCmd)
    Write-Host ""
    Write-Host "===================================================================" -ForegroundColor Yellow
    Write-Host " Virtual Machine Platform / WSL2 habilitados com sucesso!" -ForegroundColor Yellow
    Write-Host " REINICIE o Windows uma única vez para ativar a virtualização e" -ForegroundColor Yellow
    Write-Host " depois execute novamente: .\infra\bootstrap-windows.ps1 -StopLocal" -ForegroundColor White
    Write-Host "===================================================================" -ForegroundColor Yellow
    exit 0
}

# 3. Install or upgrade Docker Desktop via winget (IaC)
$dockerBin = Resolve-DockerBin
$needsInstall = (-not $dockerBin)
if ($needsInstall -or $UpgradeDocker) {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        Write-Error "winget não encontrado. Atualize o 'App Installer' na Microsoft Store para provisionamento automático."
        exit 1
    }
    $pin = $versions["DOCKER_DESKTOP_VERSION"]
    if ($needsInstall) {
        Write-Host "[IaC 1/5] Instalando Docker Desktop via winget..." -ForegroundColor Cyan
        $args = @("install", "--id", "Docker.DockerDesktop", "-e", "--accept-package-agreements", "--accept-source-agreements")
        if ($pin) { $args += @("--version", $pin) }
        & winget @args
    } else {
        Write-Host "[IaC 1/5] Atualizando Docker Desktop via winget..." -ForegroundColor Cyan
        $args = @("upgrade", "--id", "Docker.DockerDesktop", "-e", "--accept-package-agreements", "--accept-source-agreements")
        if ($pin) { $args += @("--version", $pin) }
        & winget @args
    }
    $dockerBin = Resolve-DockerBin
    if (-not $dockerBin) {
        Write-Host "Docker Desktop instalado! Pode ser necessário reiniciar a sessão/PC caso o WSL2 tenha sido ativado agora." -ForegroundColor Yellow
        exit 0
    }
} else {
    Write-Host "[IaC 1/5] Docker encontrado: $(& $dockerBin --version)" -ForegroundColor Green
}

function Test-DockerDaemon([string]$bin) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $bin info *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    } finally {
        $ErrorActionPreference = $prev
    }
}

# 3. Ensure Docker daemon is running
Write-Host "[IaC 2/5] Verificando daemon do Docker..." -ForegroundColor Cyan
$daemonReady = Test-DockerDaemon $dockerBin

if (-not $daemonReady) {
    $desktopExe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (Test-Path $desktopExe) {
        Write-Host "  Iniciando Docker Desktop (pode levar até 2 min no 1º boot)..." -ForegroundColor Yellow
        Start-Process -FilePath $desktopExe
    }
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 2
        if (Test-DockerDaemon $dockerBin) {
            $daemonReady = $true
            break
        }
    }
    if (-not $daemonReady) {
        Write-Error "Daemon do Docker não respondeu em 120s. Se for a 1ª abertura do Docker Desktop, aceite os termos na janela dele e rode novamente."
        exit 1
    }
}
Write-Host "  Docker daemon ONLINE!" -ForegroundColor Green

# 4. Optional: stop bare-metal servers on ports 3000/8000 to avoid port conflict
if ($StopLocal -and (Test-Path (Join-Path $repoRoot "start.ps1"))) {
    Write-Host "[IaC 3/5] Encerrando processos locais (portas 3000/8000)..." -ForegroundColor Yellow
    & powershell -ExecutionPolicy Bypass -File (Join-Path $repoRoot "start.ps1") -Stop
} else {
    Write-Host "[IaC 3/5] Mantendo processos existentes (use -StopLocal se porta 3000 estiver ocupada)." -ForegroundColor DarkGray
}

# 5. Generate .env with 256-bit Fernet secret key if missing
$envPath = Join-Path $repoRoot ".env"
if (-not (Test-Path $envPath)) {
    Write-Host "[IaC 4/5] Gerando .env com LLM_QUIZ_SECRET_KEY aleatória..." -ForegroundColor Cyan
    $content = Get-Content (Join-Path $repoRoot ".env.example") -Raw
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = [Convert]::ToBase64String($bytes)
    $content = [regex]::Replace($content, '(?m)^LLM_QUIZ_SECRET_KEY=.*$', "LLM_QUIZ_SECRET_KEY=$secret")
    Set-Content -Path $envPath -Value $content -Encoding UTF8
} else {
    Write-Host "[IaC 4/5] .env já existe (preservado)." -ForegroundColor Green
}

# 6. Build and start full plug-and-play stack
Write-Host "[IaC 5/5] Subindo stack Docker Compose..." -ForegroundColor Cyan
if ($Gpu) {
    & $dockerBin compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
} elseif ($Cloud) {
    & $dockerBin compose up -d --build --no-deps backend frontend
} else {
    & $dockerBin compose up -d --build
}
if ($LASTEXITCODE -ne 0) {
    Write-Error "Falha ao subir stack via docker compose."
    exit 1
}

Write-Host "`n===================================================================" -ForegroundColor Green
Write-Host " Stack IaC online em: http://localhost:3000" -ForegroundColor Green
Write-Host " Progresso do download do modelo (1ª execução):" -ForegroundColor Green
Write-Host "   docker logs -f llm-quiz-ollama-init" -ForegroundColor White
Write-Host "===================================================================" -ForegroundColor Green
