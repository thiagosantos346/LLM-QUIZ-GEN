#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Zero-touch Infrastructure-as-Code (IaC) bootstrap for Ubuntu/Debian VPS.
# Installs/upgrades Docker Engine + Compose plugin from Docker's official signed APT repo,
# optionally configures NVIDIA Container Toolkit (--gpu), and deploys the full stack.
#
# Usage:
#   sudo ./infra/bootstrap-vps.sh                  # Full CPU stack (Docker + Ollama + Gemma 4 + App)
#   sudo ./infra/bootstrap-vps.sh --gpu            # Same + NVIDIA GPU runtime
#   sudo ./infra/bootstrap-vps.sh --cloud          # Lightweight VPS (Docker + Backend + Frontend only)
#   sudo ./infra/bootstrap-vps.sh --upgrade-docker # Upgrade Docker Engine to latest/pinned version in infra/versions.env

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

# Load declarative IaC versions
if [ -f "${SCRIPT_DIR}/versions.env" ]; then
  # shellcheck disable=SC1091
  source "${SCRIPT_DIR}/versions.env"
fi

MODE="cpu"
UPGRADE_DOCKER="false"
for arg in "$@"; do
  case "$arg" in
    --gpu) MODE="gpu" ;;
    --cloud) MODE="cloud" ;;
    --upgrade-docker) UPGRADE_DOCKER="true" ;;
    *) echo "Opção desconhecida: $arg (use --gpu, --cloud ou --upgrade-docker)"; exit 1 ;;
  esac
done

SUDO=""
if [ "$(id -u)" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then
    SUDO="sudo"
  else
    echo "Erro: execute como root ou instale sudo."
    exit 1
  fi
fi

install_or_upgrade_docker_apt() {
  echo "[IaC] Configurando repositório oficial assinado da Docker..."
  ${SUDO} apt-get update -y
  ${SUDO} apt-get install -y ca-certificates curl gnupg lsb-release

  ${SUDO} install -m 0755 -d /etc/apt/keyrings
  if [ ! -f /etc/apt/keyrings/docker.asc ]; then
    ${SUDO} curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc 2>/dev/null \
      || ${SUDO} curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
    ${SUDO} chmod a+r /etc/apt/keyrings/docker.asc
  fi

  # Detect distro (ubuntu/debian)
  # shellcheck disable=SC1091
  source /etc/os-release
  DISTRO_ID="${ID:-ubuntu}"
  CODENAME="${VERSION_CODENAME:-$(lsb_release -cs)}"

  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/${DISTRO_ID} ${CODENAME} stable" \
    | ${SUDO} tee /etc/apt/sources.list.d/docker.list >/dev/null

  ${SUDO} apt-get update -y

  if [ -n "${DOCKER_CE_VERSION_PREFIX:-}" ]; then
    VER="$(apt-cache madison docker-ce | awk '{print $3}' | grep "${DOCKER_CE_VERSION_PREFIX}" | head -n 1 || true)"
    if [ -z "${VER}" ]; then
      echo "Erro: versão Docker '${DOCKER_CE_VERSION_PREFIX}' não encontrada no repositório APT."
      exit 1
    fi
    echo "[IaC] Instalando/fixando Docker Engine versão ${VER}..."
    ${SUDO} apt-get install -y \
      "docker-ce=${VER}" "docker-ce-cli=${VER}" containerd.io docker-buildx-plugin docker-compose-plugin
  else
    echo "[IaC] Instalando/atualizando Docker Engine + Compose Plugin (estável)..."
    ${SUDO} apt-get install -y \
      docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  fi

  ${SUDO} systemctl enable --now docker
  if [ -n "${SUDO_USER:-}" ] && ! id -nG "${SUDO_USER}" | grep -qw docker; then
    ${SUDO} usermod -aG docker "${SUDO_USER}"
    echo "[IaC] Usuário '${SUDO_USER}' adicionado ao grupo docker."
  fi
}

install_nvidia_toolkit() {
  if command -v nvidia-ctk >/dev/null 2>&1; then
    echo "[IaC] NVIDIA Container Toolkit já instalado."
    return
  fi
  echo "[IaC] Instalando NVIDIA Container Toolkit para aceleração GPU..."
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | ${SUDO} gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    | ${SUDO} tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
  ${SUDO} apt-get update -y
  ${SUDO} apt-get install -y nvidia-container-toolkit
  ${SUDO} nvidia-ctk runtime configure --runtime=docker
  ${SUDO} systemctl restart docker
}

# 1. Ensure Docker Engine + Compose plugin
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1 || [ "${UPGRADE_DOCKER}" = "true" ]; then
  install_or_upgrade_docker_apt
else
  echo "[IaC] Docker já instalado: $(docker --version) | $(docker compose version)"
fi

# 2. Optional NVIDIA GPU runtime
if [ "${MODE}" = "gpu" ]; then
  install_nvidia_toolkit
fi

# 3. Delegate to idempotent stack deploy
chmod +x "${REPO_ROOT}/deploy.sh"
if [ "${MODE}" = "gpu" ]; then
  "${REPO_ROOT}/deploy.sh" --gpu
elif [ "${MODE}" = "cloud" ]; then
  "${REPO_ROOT}/deploy.sh" --cloud
else
  "${REPO_ROOT}/deploy.sh"
fi

# 4. Wait for live healthcheck
APP_PORT="$(grep -E '^APP_PORT=' .env | cut -d= -f2 || echo 3000)"
APP_PORT="${APP_PORT:-3000}"
echo "[IaC] Aguardando healthcheck em http://127.0.0.1:${APP_PORT}/health ..."
for i in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${APP_PORT}/health" >/dev/null 2>&1; then
    echo "[IaC] SUCESSO! Aplicação saudável em http://127.0.0.1:${APP_PORT}"
    exit 0
  fi
  sleep 2
done

echo "[IaC] Aviso: stack iniciada, mas /health ainda aquecendo. Verifique: docker compose ps"
