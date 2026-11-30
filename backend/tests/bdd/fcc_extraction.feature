# SPDX-License-Identifier: AGPL-3.0-only
Feature: Extração Fiel de Provas FCC / PCI Concursos em 2 Colunas

  Scenario: Limpar marcas d'água, quebrar alternativas (A)-(E), preservar texto associado e ignorar RASCUNHO
    Given um PDF real simulado da FCC TRT24 com marcas d'água PCI, texto associado 1 a 4, diagrama na questão 3 e quadro RASCUNHO
    When executo a extração via POST /api/v1/extractions/pdf com gabarito
    Then as 4 questões devem ser persistidas sem marcas d'água e com alternativas A até E reais
    And apenas a questão 3 deve possuir imagem recortada e o quadro RASCUNHO não deve gerar PNG
