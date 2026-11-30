# SPDX-License-Identifier: AGPL-3.0-only
Feature: Serviço Gerenciado de LLM Local (GTX 1650 4 GB VRAM) e Roteamento por Papel

  Scenario: Iniciar motor local otimizado, baixar preset e rotear papéis simultaneamente
    Given uma API FastAPI com runtime Ollama simulado em GTX 1650 4 GB
    When inicio o motor local via POST /api/v1/local-llm/start
    Then as variáveis OLLAMA_FLASH_ATTENTION, OLLAMA_KV_CACHE_TYPE e OLLAMA_MAX_LOADED_MODELS devem ser injetadas
    And o status deve retornar 4 presets otimizados e o serviço rodando
    When configuro EMBEDDINGS para prof-ollama e GENERATION para prof-groq
    Then o roteamento simultâneo deve persistir ambos os papéis sem conflito
    When disparo o download de qwen3:4b e encerro o motor via POST /api/v1/local-llm/stop
    Then o progresso do download deve estar disponível e o serviço deve parar liberando a VRAM
