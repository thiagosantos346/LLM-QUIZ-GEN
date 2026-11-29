Feature: Montagem de simulado e regras de feedback
  Como candidato
  Quero montar um simulado por texto do edital e escolher quando ver o gabarito
  Para treinar com feedback imediato ou simular uma prova real

  Scenario: Montagem por texto colado do edital respeitando o limite disponível
    Given o banco de questões e o edital carregados no montador
    When colo o texto de edital "Atos Administrativos; Probabilidade" solicitando 10 questões
    Then o plano deve selecionar os tópicos correspondentes com 100% de cobertura e limitar ao total disponível

  Scenario: Bloqueio de gabarito no modo prova real (end_of_exam)
    Given uma sessão de simulado no modo "end_of_exam" com a questão "fgv-2023-rl-3"
    When marco a alternativa "A" sem finalizar a prova
    Then o feedback da questão deve permanecer oculto até a finalização

  Scenario: Liberação imediata no modo treino ativo (immediate)
    Given uma sessão de simulado no modo "immediate" com a questão "fgv-2023-rl-3"
    When marco a alternativa "A" e confirmo a resposta
    Then o sistema deve revelar imediatamente o gabarito "C" e o diagnóstico "Produto simples"
