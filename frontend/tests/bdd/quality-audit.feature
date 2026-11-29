Feature: Auditoria anti-viés de itens gerados
  Para evitar itens que o candidato acerta por pistas e não por conhecimento
  Quero que a cadeia de auditoria detecte viés de tamanho e reprove itens ambíguos

  Scenario: Gabarito significativamente mais longo que os distratores
    Given uma questão cujo gabarito "C" é muito mais longo que as demais alternativas
    When executo a cadeia de auditoria com Blind Solver respondendo "C"
    Then o viés de tamanho deve ser detectado e o item deve ser reprovado

  Scenario: Item equilibrado aprovado
    Given uma questão com alternativas de tamanho equilibrado e gabarito "B"
    When executo a cadeia de auditoria com Blind Solver respondendo "B"
    Then o item deve ser aprovado sem viés de tamanho
