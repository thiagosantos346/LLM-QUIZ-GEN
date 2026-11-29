Feature: Gestão de editais e painel estatístico de desempenho
  Como candidato
  Quero cadastrar um edital colando o conteúdo programático e vinculá-lo aos simulados
  Para acompanhar minha evolução e armadilhas cognitivas por eixo do edital

  Scenario: Cadastro de edital por texto colado e atualização imediata das estatísticas após finalizar a prova
    Given que o repositório de editais e de estatísticas estão limpos
    When cadastro o edital "TCE-GO Controle" com o bloco "Banco de Dados" e texto "Linguagem SQL; propriedades ACID."
    And realizo um simulado vinculado a esse edital respondendo "A" na questão "ti-db-postgres-1"
    Then as estatísticas do edital devem registrar 1 simulado, 0% de acerto e a armadilha "Confusão entre conceitos correlatos"
