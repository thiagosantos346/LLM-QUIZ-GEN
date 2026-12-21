# Deploy Plug-and-Play (VPS / Docker) & Estratégia de Modelos no CI/CD

## Por que os modelos (GB) nunca vão para o Git?

Modelos LLM (`gemma4:e2b`, ~5–7 GB) **não devem** ser versionados no Git nem embutidos na imagem Docker:
- O GitHub bloqueia arquivos acima de 100 MB (e Git LFS gera custo e lentidão em CI).
- Imagens Docker de 10 GB tornam cada deploy lento e frágil.

### Solução adotada (Arquitetura em 3 camadas)
1. **Git (apenas código + infra):** contém `backend/`, `frontend/`, `Dockerfile`s, `docker-compose.yml`, `.env.example`, `deploy.sh` e `.github/workflows/ci.yml`.
2. **CI/CD (GitHub Actions):** roda `ruff`, `mypy`, `pytest` (107 testes), `tsc`, `vitest` (113 testes), `next build` e `docker compose build` **100% desacoplados de modelos pesados** (com mocks/ports), em ~2 minutos.
3. **Runtime / VPS (Volume Persistente + Init Container):** ao subir a stack na VPS, o serviço `ollama-init` baixa automaticamente o modelo configurado em `OLLAMA_DEFAULT_MODEL` (padrão `gemma4:e2b`) **uma única vez** para o volume persistente `llm_quiz_ollama_models`. Em redeploys futuros do código, o modelo já está em cache e a aplicação volta em segundos.

---

## Deploy Zero-Touch via IaC (Instala Docker + Modelos + App)

Nenhuma etapa manual é necessária — até a instalação e atualização do Docker são gerenciadas via código pelo manifesto [infra/versions.env](infra/versions.env):

### Em qualquer VPS Linux zerada (Ubuntu/Debian)
```bash
git clone https://github.com/thiagosantos346/LLM-QUIZ-GEN.git
cd LLM-QUIZ-GEN
chmod +x infra/bootstrap-vps.sh
sudo ./infra/bootstrap-vps.sh              # Instala Docker (repo oficial assinado) + sobe stack completa
# sudo ./infra/bootstrap-vps.sh --gpu      # Mesmo + NVIDIA Container Toolkit
# sudo ./infra/bootstrap-vps.sh --cloud    # VPS leve (2 GB RAM) sem Ollama local
# sudo ./infra/bootstrap-vps.sh --upgrade-docker  # Atualiza o Docker Engine via código
```

### Em qualquer máquina Windows (100% Headless — SEM Docker Desktop / SEM GUI)
O script abaixo instala/ativa **WSL2 + Ubuntu-24.04** sem interface gráfica, habilita `systemd` e delega a instalação do **Docker Engine puro (`docker-ce`)** para o **mesmo `infra/bootstrap-vps.sh`** da VPS (paridade total dev ↔ produção):
```powershell
git clone https://github.com/thiagosantos346/LLM-QUIZ-GEN.git
cd LLM-QUIZ-GEN
powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -StopLocal
# Para atualizar o Docker Engine via código no futuro:
# powershell -ExecutionPolicy Bypass -File .\infra\bootstrap-windows.ps1 -UpgradeDocker
```

---

## Deploy Rápido (quando o Docker já está instalado)

Pré-requisitos na VPS (Ubuntu/Debian): `git` e `docker` (com plugin `docker compose`).

```bash
git clone https://github.com/thiagosantos346/LLM-QUIZ-GEN.git
cd LLM-QUIZ-GEN
chmod +x deploy.sh
./deploy.sh
```

### Modos disponíveis
| Comando | Cenário ideal | O que sobe |
|---|---|---|
| `./deploy.sh` | VPS padrão com CPU (≥ 8 GB RAM) | `ollama` + `ollama-init` (baixa `gemma4:e2b`) + `backend` + `frontend` |
| `./deploy.sh --gpu` | VPS com GPU NVIDIA (`nvidia-container-toolkit`) | Mesmo acima com aceleração CUDA na GPU |
| `./deploy.sh --cloud` | VPS econômica (2 GB RAM) usando OpenRouter/Groq | Apenas `backend` + `frontend` (configure a API key na UI) |

### O que o `deploy.sh` faz automaticamente
1. Cria `.env` a partir de `.env.example` (se não existir) e gera uma `LLM_QUIZ_SECRET_KEY` aleatória de 256 bits para criptografar chaves de API no SQLite.
2. Compila e sobe os containers com volumes persistentes:
   - `llm_quiz_ollama_models`: pesos dos modelos baixados (nunca perdidos ao atualizar o código).
   - `llm_quiz_backend_storage`: banco SQLite (`exam_engine.db`), PDFs do Cofre, imagens extraídas, ChromaDB e `.secret.key`.
3. Configura o backend automaticamente para apontar para `http://ollama:11434` com `gemma4:e2b` ativo por padrão.

### Atualizando a VPS após novos commits
```bash
git pull origin main
./deploy.sh
```
O código é atualizado e reconstruído sem baixar o modelo novamente e sem perder nenhum dado do banco.

### Acompanhamento e Logs
```bash
# Ver progresso do download inicial do modelo (1ª vez)
docker logs -f llm-quiz-ollama-init

# Ver status e saúde dos serviços
docker compose ps

# Ver logs do backend
docker logs -f llm-quiz-backend
```
