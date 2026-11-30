# SPDX-License-Identifier: AGPL-3.0-only
Feature: Inspeção Passiva HTTP, Atualização de Modelos e Roteamento por Papel

  Scenario: Consultar status HTTP, cruzar presets instalados, atualizar modelo e rotear papéis
    Given uma API FastAPI conectada a um servidor Ollama externo simulado via HTTP
    When consulto GET /api/v1/local-llm/status
    Then o status deve indicar online true, modelos instalados e is_installed nos presets
    And as rotas legadas /start e /stop não devem existir
    When configuro EMBEDDINGS para prof-ollama e GENERATION para prof-groq
    Then o roteamento simultâneo deve persistir ambos os papéis sem conflito
    When disparo POST /api/v1/local-llm/models/update para qwen3:4b
    Then o progresso da atualização deve estar disponível em GET /api/v1/local-llm/models/update/qwen3:4b
