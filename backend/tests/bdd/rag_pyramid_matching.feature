Feature: Mapeamento curricular híbrido e Pirâmide de Conhecimento
  Como candidato estudando por um edital específico
  Quero extrair um PDF agnóstico e consultar os tópicos do edital TCE GO - TI
  Para receber questões ranqueadas com aderência multi-tópico

  Scenario: Extrair PDF, indexar automaticamente e encontrar questão pirâmide no TCE GO - TI
    Given uma API FastAPI limpa com SQLite e índice RAG vazios
    When envio um PDF com uma questão sobre "Model Context Protocol (MCP) e RAG" e outra sobre "PostgreSQL e ACID"
    And consulto o endpoint de mapeamento curricular para os tópicos do edital "TCE GO - TI"
    Then a questão de MCP e RAG deve aparecer com is_pyramid_question verdadeiro e 2 tópicos cobertos
