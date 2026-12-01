# SPDX-License-Identifier: AGPL-3.0-only
Feature: Inspeção Passiva HTTP de LLMs Locais e Roteamento por Papel

  Scenario: Consultar status HTTP, cruzar presets leves e rotear papéis sem rotas de pull
    Given uma API FastAPI conectada a um servidor Ollama externo simulado via HTTP
    When consulto GET /api/v1/local-llm/status
    Then o status deve indicar online true, modelos instalados e apenas os 2 presets oficiais
    And as rotas legadas /start, /stop e /models/update não devem existir
    When configuro EMBEDDINGS para prof-ollama e GENERATION para prof-groq
    Then o roteamento simultâneo deve persistir ambos os papéis sem conflito
