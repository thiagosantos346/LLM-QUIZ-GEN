# SPDX-License-Identifier: AGPL-3.0-only
<#
.SYNOPSIS
  Zero-touch 100% HEADLESS Infrastructure-as-Code (IaC) bootstrap para Windows.
  SEM Docker Desktop, SEM GUI: habilita WSL2 + Ubuntu headless, ativa systemd e executa
  o MESMO `infra/bootstrap-vps.sh` usado em produção na VPS Linux (Docker Engine puro `docker-ce`).
.EXAMPLES
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -StopLocal
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -UpgradeDocker
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -Gpu -StopLocal
  powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -Cloud -StopLocal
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
$distro = if ($versions["WSL_DISTRO"]) { $versions["WSL_DISTRO"] } else { "Ubuntu-24.04" }

function Invoke-WslSafe([string[]]$WslArgs) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = (& wsl @WslArgs 2>&1 | Out-String)
        return @{ ExitCode = $LASTEXITCODE; Output = $out }
    } finally {
        $ErrorActionPreference = $prev
    }
}

# 2. Ensure WSL2 kernel & VirtualMachinePlatform (headless, no GUI)
Write-Host "[IaC 1/4] Verificando WSL2 e distribuição headless ($distro)..." -ForegroundColor Cyan
$status = Invoke-WslSafe @("--status")
if ($status.ExitCode -ne 0 -or $status.Output -match "não está instalado|not installed|Virtual Machine Platform|not enabled") {
    Write-Host "  Instalando WSL2 + $distro em modo headless (requer UAC uma única vez)..." -ForegroundColor Yellow
    $cmd = "wsl --install -d $distro --no-launch"
    Start-Process powershell -Verb RunAs -Wait -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $cmd)
    Write-Host ""
    Write-Host "===================================================================" -ForegroundColor Yellow
    Write-Host " WSL2 + $distro preparados!" -ForegroundColor Yellow
    Write-Host " REINICIE o Windows uma única vez para ativar o kernel WSL2 e" -ForegroundColor Yellow
    Write-Host " depois execute novamente: .\infra\bootstrap-windows.ps1 -StopLocal" -ForegroundColor White
    Write-Host "===================================================================" -ForegroundColor Yellow
    exit 0
}

# Ensure target distro is installed
$listRes = Invoke-WslSafe @("-l", "-q")
$installedDistros = ($listRes.Output -replace "`0", "") -split "`r?`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ }
if ($installedDistros -notcontains $distro) {
    Write-Host "  Instalando distribuição Linux headless '$distro'..." -ForegroundColor Yellow
    & wsl --install -d $distro --no-launch
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Falha ao instalar $distro no WSL2."
        exit 1
    }
}
Write-Host "  WSL2 + $distro prontos!" -ForegroundColor Green

# 3. Ensure systemd=true inside WSL2 (needed for `systemctl enable --now docker`)
Write-Host "[IaC 2/4] Garantindo systemd=true em /etc/wsl.conf ($distro)..." -ForegroundColor Cyan
$checkSystemd = Invoke-WslSafe @("-d", $distro, "-u", "root", "--", "sh", "-c", "grep -q 'systemd=true' /etc/wsl.conf 2>/dev/null")
if ($checkSystemd.ExitCode -ne 0) {
    Write-Host "  Configurando /etc/wsl.conf e reiniciando instância $distro..." -ForegroundColor Yellow
    & wsl -d $distro -u root -- sh -c "printf '[boot]\nsystemd=true\n' > /etc/wsl.conf"
    & wsl --terminate $distro
    Start-Sleep -Seconds 2
}

# 4. Optional: stop bare-metal Windows processes on ports 3000/8000
if ($StopLocal -and (Test-Path (Join-Path $repoRoot "start.ps1"))) {
    Write-Host "[IaC 3/4] Encerrando processos locais Windows (portas 3000/8000)..." -ForegroundColor Yellow
    & powershell -ExecutionPolicy Bypass -File (Join-Path $repoRoot "start.ps1") -Stop
} else {
    Write-Host "[IaC 3/4] Mantendo processos locais (use -StopLocal se porta 3000 estiver ocupada)." -ForegroundColor DarkGray
}

# 5. Delegate 100% to the SAME Linux VPS IaC script (`infra/bootstrap-vps.sh`) inside WSL2!
$drive = $repoRoot.Substring(0, 1).ToLower()
$rest = ($repoRoot.Substring(2) -replace '\\', '/')
$wslRepoPath = "/mnt/$drive$rest"

$vpsFlags = @()
if ($Gpu) { $vpsFlags += "--gpu" }
if ($Cloud) { $vpsFlags += "--cloud" }
if ($UpgradeDocker) { $vpsFlags += "--upgrade-docker" }
$flagStr = ($vpsFlags -join " ").Trim()

Write-Host "[IaC 4/4] Executando infra/bootstrap-vps.sh (Docker Engine puro, sem GUI) dentro do WSL2..." -ForegroundColor Cyan
# Keep WSL2 headless instance alive in background so Windows does not auto-suspend Docker Engine
Start-Process -FilePath "wsl.exe" -WindowStyle Hidden -ArgumentList @("-d", $distro, "-u", "root", "--", "sh", "-c", "while true; do sleep 3600; done")
$bashCmd = "cd '$wslRepoPath' && sed -i 's/\r$//' infra/bootstrap-vps.sh deploy.sh infra/versions.env && chmod +x infra/bootstrap-vps.sh deploy.sh && ./infra/bootstrap-vps.sh $flagStr"
& wsl -d $distro -u root -- bash -c $bashCmd
if ($LASTEXITCODE -ne 0) {
    Write-Error "Falha durante a execução do bootstrap IaC no WSL2."
    exit 1
}

Write-Host "`n===================================================================" -ForegroundColor Green
Write-Host " Stack 100% HEADLESS (sem GUI) online em: http://localhost:3000" -ForegroundColor Green
Write-Host " Progresso do download do modelo (1ª execução):" -ForegroundColor Green
Write-Host "   wsl -d $distro -u root -- docker logs -f llm-quiz-ollama-init" -ForegroundColor White
Write-Host "===================================================================" -ForegroundColor Green
