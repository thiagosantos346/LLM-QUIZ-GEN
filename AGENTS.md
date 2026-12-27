# AGENTS.md — Delta do Projeto (`LLM-QUIZ-GEN`)

> **Hub Central:** `C:\Users\thiag\agent-hub` (regras globais, regras por stack `python-fastapi.md`, `nextjs-clean-arch.md`, `docker.md` e workflows `/plan`, `/review`, `/release`).

## Stack e Arquitetura
- **Monorepo:** Frontend em Next.js App Router + TypeScript estrito (`frontend/`) e Backend em Python 3.12 + FastAPI + RAG (`backend/`).
- **Arquitetura:** Clean Architecture em 4 camadas (`domain/`, `application/`, `infrastructure/`, `presentation/`) — ver `docs/ADR-001-architecture.md`.
- **LLM:** Conectores **OpenAI-compatible** (`local-llm/` com Ollama ou provedor compatível), sem acoplamento a Google Cloud ou SDK proprietário.
- **Licença:** `AGPL-3.0-only`.

## Comandos Principais
- **Frontend (`frontend/`):** `npm run dev`, `npm run typecheck`, `npm run lint`, `npm test` (Vitest + Gherkin/BDD), `npm run build`.
- **Backend (`backend/`):**
  - `.\.venv\Scripts\uvicorn.exe src.presentation.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir src`
  - `ruff check src tests` | `mypy src` | `pytest -q` (testes sem depender de pesos de modelo local).
- **LLM Local:** `powershell -ExecutionPolicy Bypass -File .\local-llm\provision.ps1`
- **Docker:** `docker compose config -q` | `docker compose build backend frontend`

## Exceções e Notas Locais
- O cliente MCP interno de provas (`backend/src/infrastructure/mcp/pci_concursos_mcp_client.py`) é código da aplicação e permanece neste repositório.
- Manter `.vscode/settings.json` (`python.terminal.useEnvFile: true`) preservado.
