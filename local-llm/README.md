# Local LLM Runtime (`local-llm/`)

Camada autônoma de provisionamento do runtime **Ollama** na porta `11434` (`http://127.0.0.1:11434`), otimizada para **NVIDIA GTX 1650 (4 GB VRAM)** + **Core i5-11300H**.

O backend (`8000`) e o frontend (`3000`) atuam exclusivamente como **clientes HTTP passivos** — nunca disparam downloads remotos nem gerenciam processos locais.

## Modelos Oficiais (100% Residentes em 4 GB VRAM)

| Modelo | Tamanho | VRAM Estimada | Papel Padrão |
| :--- | :---: | :---: | :--- |
| `deepseek-r1:1.5b` (`Q4_K_M`) | ~1,1 GB | ~1,1 GB | Raciocínio / *Blind Solver* / Geração Local Rápida |
| `nomic-embed-text` | ~274 MB | ~275 MB | Embeddings RAG Local |

## Como Provisionar (Windows PowerShell)

Para evitar limitação de velocidade (throttling) em downloads anônimos do Hugging Face, autentique uma única vez com seu token gratuito (`Read` em https://huggingface.co/settings/tokens):

```powershell
powershell -ExecutionPolicy Bypass -File .\local-llm\provision.ps1 -Login
```

Ou passe o token diretamente (ou via variável `HF_TOKEN`):

```powershell
powershell -ExecutionPolicy Bypass -File .\local-llm\provision.ps1 -HfToken hf_SEU_TOKEN
```

Nas próximas execuções (já autenticado):

```powershell
powershell -ExecutionPolicy Bypass -File .\local-llm\provision.ps1
```

O script:
1. Aplica `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1` e `OLLAMA_HOST=127.0.0.1:11434`.
2. Verifica `http://127.0.0.1:11434/api/tags` e sobe `ollama serve` apenas se estiver parado.
3. Limpa eventuais `.gguf` incompletos (`< 1 GB`) em `local-llm/models/`, garante `huggingface_hub` (`hf` CLI) na `.venv` do backend, executa `hf download bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF DeepSeek-R1-Distill-Qwen-1.5B-Q4_K_M.gguf --local-dir local-llm/models`, gera `local-llm/models/Modelfile` (`num_ctx 4096`, `num_thread 4`, `num_gpu -1`) e registra `deepseek-r1:1.5b` via `ollama create`.
4. Garante `nomic-embed-text` para o RAG local.

Use `-ForceRecreate` para recriar `deepseek-r1:1.5b` a partir do GGUF local.
