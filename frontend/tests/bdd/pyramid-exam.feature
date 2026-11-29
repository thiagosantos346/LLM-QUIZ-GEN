Feature: Pirâmide de conhecimento e simulado
  Como candidato
  Quero filtrar questões pela árvore do edital e resolver um simulado
  Para receber diagnóstico do erro cognitivo por distrator

  Scenario: Selecionar um tópico pai ativa seus subtópicos
    Given o banco de questões mockado e o edital carregados
    When seleciono o tópico "Direito Administrativo" na pirâmide
    Then devo ver somente questões de Direito Administrativo ordenadas por aderência

  Scenario: Erro em simulado gera diagnóstico do distrator
    Given uma sessão de simulado com a questão "fgv-2023-rl-3"
    When marco a alternativa "A" e finalizo o simulado
    Then o resultado deve apontar o erro cognitivo "Produto simples"
