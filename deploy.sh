#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Plug-and-play deploy script for any Linux VPS (Ubuntu/Debian) with Docker Compose.
# Usage:
#   ./deploy.sh          # CPU / padrão (sobe Ollama + baixa gemma4:e2b + Backend + Frontend)
#   ./deploy.sh --gpu    # Com aceleração NVIDIA GPU
#   ./deploy.sh --cloud  # Modo leve sem Ollama local (use OpenRouter/Groq na UI)

set -euo pipefail

MODE="cpu"
for arg in "$@"; do
  case "$arg" in
    --gpu) MODE="gpu" ;;
    --cloud) MODE="cloud" ;;
    *) echo "Opção desconhecida: $arg (use --gpu ou --cloud)"; exit 1 ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "Erro: Docker não encontrado. Instale com: curl -fsSL https://get.docker.com | sh"
  exit 1
fi

if [ ! -f .env ]; then
  echo "[deploy] Criando .env a partir de .env.example..."
  cp .env.example .env
  if command -v openssl >/dev/null 2>&1; then
    SECRET="$(openssl rand -base64 32)"
    sed -i "s|^LLM_QUIZ_SECRET_KEY=.*|LLM_QUIZ_SECRET_KEY=${SECRET}|" .env
    echo "[deploy] LLM_QUIZ_SECRET_KEY gerada automaticamente."
  fi
fi

echo "[deploy] Iniciando stack no modo: ${MODE}"
case "$MODE" in
  gpu)
    docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
    ;;
  cloud)
    docker compose up -d --build --no-deps backend frontend
    ;;
  *)
    docker compose up -d --build
    ;;
esac

APP_PORT="$(grep -E '^APP_PORT=' .env | cut -d= -f2 || echo 3000)"
APP_PORT="${APP_PORT:-3000}"
echo ""
echo "==================================================================="
echo " LLM-QUIZ-GEN online em: http://localhost:${APP_PORT}"
echo " Acompanhe o download inicial do modelo (1ª vez apenas):"
echo "   docker logs -f llm-quiz-ollama-init"
echo "==================================================================="
