# SPDX-License-Identifier: AGPL-3.0-only
Feature: Limpeza Completa e Atômica do Banco de Questões

  Scenario: Limpar banco exige confirmação explícita e preserva editais e perfis LLM
    Given um banco populado com questões, imagens recortadas, índice RAG, edital e perfil LLM
    When chamo DELETE /api/v1/questions sem confirm=true
    Then a API deve retornar 400 e manter todas as questões intactas
    When chamo DELETE /api/v1/questions?confirm=true
    Then a API deve retornar 200 zerando SQLite, ChromaDB, BM25 e imagens PNG mantendo o .gitkeep
    And os editais cadastrados e perfis LLM devem permanecer preservados
