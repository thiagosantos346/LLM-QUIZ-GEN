Feature: Extração agnóstica de questões e pareamento com gabarito
  Como engenheiro da plataforma
  Quero extrair questões preservando texto associado e parear com gabarito oficial
  Para armazenar itens agnósticos prontos para uso no banco

  Scenario: Texto associado compartilhado e questão anulada no gabarito
    Given um caderno de prova com texto associado para as questões 1 a 2 e sem gabarito inicial
    When segmento as questões e aplico o gabarito com questão 1 "B" e questão 2 "ANULADA"
    Then ambas as questões devem conter o texto associado e os status "valida" e "anulada"
