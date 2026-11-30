# Runtime Local de LLMs (`local-llm/`)

Módulo 100% independente do `backend/` e do `frontend/`, otimizado para:
- **GPU:** NVIDIA GeForce GTX 1650 (4 GB VRAM)
- **CPU:** Intel Core i5-11300H (4 núcleos físicos, AVX2)
- **RAM:** 16 GB DDR4

## Opção 1 — Windows Nativo (Recomendado)

Na raiz do repositório, execute uma única vez:

```powershell
.\local-llm\provision.ps1
```

O script é idempotente:
1. Configura `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1` e `OLLAMA_HOST=127.0.0.1:11434`.
2. Inicia `ollama serve` caso ainda não esteja respondendo na porta `11434`.
3. Faz `ollama pull` dos 4 modelos recomendados (`nomic-embed-text`, `qwen3:4b`, `qwen2.5vl:3b`, `qwen2.5:7b`).

## Opção 2 — Docker com GPU NVIDIA

```bash
docker compose -f local-llm/docker-compose.yml up -d
```

Após subir o servidor local, o backend consome `http://127.0.0.1:11434` exclusivamente via HTTP (ou via variável `OLLAMA_BASE_URL`).
