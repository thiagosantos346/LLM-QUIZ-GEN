# SPDX-License-Identifier: AGPL-3.0-only
Feature: Ingestão em Lote Resiliente com Progresso, Sanitização LaTeX e Recorte Vetorial

  Scenario: Lote com prova contendo cifrões desbalanceados e diagrama vetorial, gabarito, apostila e PDF corrompido
    Given uma API FastAPI limpa pronta para ingestão em lote resiliente
    When envio 5 PDFs misturados incluindo texto com $PATH e $x^2, diagrama vetorial e 1 PDF corrompido
    Then o endpoint deve responder 202 com job_id e o polling deve concluir em 100 por cento
    And o arquivo corrompido deve aparecer em failed_files sem derrubar o lote
    And a imagem do diagrama deve estar acessível via GET /assets/
