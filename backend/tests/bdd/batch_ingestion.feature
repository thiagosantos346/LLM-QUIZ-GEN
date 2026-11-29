Feature: Upload em lote com classificação e pareamento automático prova-gabarito
  Como candidato com dezenas de PDFs de provas e gabaritos
  Quero enviar múltiplos arquivos de uma só vez fora de ordem
  Para que o sistema identifique quem é prova, quem é gabarito e pareie automaticamente

  Scenario: Quatro PDFs misturados (2 provas e 2 gabaritos) são classificados e pareados
    Given uma API FastAPI limpa pronta para ingestão em lote
    When envio 4 PDFs misturados (FCC 2024 e FGV 2025 com seus gabaritos fora de ordem)
    Then o relatório deve registrar 2 pares casados corretamente e persistir todas as questões no SQLite
