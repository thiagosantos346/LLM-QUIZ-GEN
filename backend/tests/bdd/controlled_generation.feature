Feature: Geração controlada com fontes teóricas e auditoria anti-viés
  Como engenheiro de questões
  Quero ingerir um trecho normativo, gerar uma questão estilo FCC auditada e aprová-la para o banco
  Para disponibilizar itens validados nos simulados e no RAG

  Scenario: Ingerir norma, gerar questão FCC, auditar, aprovar e recuperar via RAG
    Given uma API FastAPI com banco de questões e fontes teóricas vazio
    When ingiro a fonte teórica "LGPD" com texto "Art. 46. Privacy by design e minimização de dados."
    And gero 1 questão no estilo "FCC" sobre "LGPD privacy by design"
    And aprovo o rascunho auditado para o banco principal
    Then a questão promovida deve ser recuperada pelo endpoint RAG para o tópico "LGPD privacy by design"
