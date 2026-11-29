Feature: Bootstrap da Plataforma de Engenharia de Questões
  Como arquiteto da plataforma
  Quero validar que o ambiente TDD/BDD, o alias @/ e a renderização básica funcionam
  Para garantir uma base sólida antes de implementar o MVP

  Scenario: Registro de questão e renderização inicial do banner
    Given que o repositório em memória e o caso de uso de registro estão configurados
    When registro uma questão válida para o certame "TCE-GO" e renderizo o banner inicial
    Then a questão deve ser persistida no repositório e o certame "TCE-GO" deve estar visível na tela
