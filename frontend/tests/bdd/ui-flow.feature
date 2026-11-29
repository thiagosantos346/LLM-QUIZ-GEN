Feature: Fluxo ponta a ponta da interface
  Como candidato a concursos
  Quero filtrar, gerar, auditar e resolver questões na interface
  Para estudar com itens de qualidade verificada

  Scenario: Gerar questão no estilo de uma banca e auditar no Quality Studio
    Given que abri o estúdio de engenharia de questões
    When gero 2 questões no estilo "ENEM"
    Then o Quality Studio deve exibir o veredito de auditoria e o status do Blind Solver
