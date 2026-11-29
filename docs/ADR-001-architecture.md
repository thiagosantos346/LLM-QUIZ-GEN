# ADR-001: Arquitetura Limpa no Frontend e Estratégia de Fake API na Etapa 1

- **Status:** Aceito
- **Data:** 2026-11-29
- **Autor:** Thiago dos Santos Silva Prado

---

## 1. Contexto

A plataforma de engenharia de questões e simulados para concursos públicos (com base inicial para o TCE-GO e arquitetura agnóstica para outras bancas) será construída de forma incremental:

- **Etapa 0:** Bootstrap, governança, licenciamento (`AGPL-3.0-only`), estrutura de monorepo e suíte de testes TDD/BDD.
- **Etapa 1 (MVP):** Interface web completa estilo NotebookLM em Next.js (App Router + TypeScript estrito), permitindo criação de cadernos, engenharia de questões e execução de simulados sem depender ainda do servidor Python/RAG.
- **Etapas 2 e 3:** Backend em Python com pipelines RAG, indexação de editais/normas e conectores LLM **OpenAI-compatible** (sem vínculo com Google Cloud).

Sem uma fronteira arquitetural explícita desde o início, o MVP tenderia a acoplar componentes React e rotas Next.js diretamente a mocks ad-hoc, gerando retrabalho severo ao integrar o backend real.

---

## 2. Decisão

Adotar **Clean Architecture (Robert C. Martin)** no diretório `frontend/src/` combinada com a estratégia de **Fake API e Repositórios em Memória** na Etapa 1:

1. **Separação estrita em quatro camadas:**
   - `src/domain/`: Entidades, Value Objects e Interfaces (**Ports**) para repositórios, estratégias de banca e provedores de geração. Zero dependência de frameworks.
   - `src/application/`: Casos de Uso e orquestração com padrões GoF (**Strategy**, **Chain of Responsibility**, **Factory**). Depende apenas de `domain/`.
   - `src/infrastructure/`: Implementações concretas (**Adapters**), incluindo repositórios em memória e uma **Fake API** na Etapa 1. Implementa as portas de `domain/`.
   - `src/presentation/`: Componentes React, hooks, estilização Tailwind CSS e renderização KaTeX. Consome casos de uso de `application/` sem conhecer detalhes de persistência ou transporte.

2. **Substituição transparente nas Etapas 2 e 3:**
   - Quando o backend Python/RAG estiver disponível em `backend/`, apenas novos adaptadores HTTP/SSE serão adicionados em `infrastructure/` implementando os mesmos `Ports` de `domain/`.
   - O conector LLM seguirá o contrato **OpenAI-compatible**, mantendo independência de fornecedor e evitando acoplamento com Google Cloud.

3. **Qualidade guiada por testes desde a Etapa 0:**
   - Testes unitários (**TDD**) com Vitest e cenários de comportamento (**BDD**) com Gherkin + `jest-cucumber` validam as camadas independentemente da UI.

---

## 3. Alternativas Consideradas

- **Desenvolvimento acoplado diretamente a hooks React + JSON estático:** descartado por dificultar a migração para o backend Python/RAG e impedir testes unitários rápidos das regras de negócio.
- **BFF (Backend-for-Frontend) acoplado em Next.js Route Handlers desde a Etapa 1:** descartado para manter a Etapa 1 enxuta e evitar duplicação de lógica que pertencerá ao serviço Python/RAG nas Etapas 2 e 3.

---

## 4. Consequências

### Positivas
- Regras de domínio e casos de uso testáveis em milissegundos sem subir servidor ou navegador.
- Troca de Fake API (Etapa 1) para API Python/RAG (Etapas 2/3) isolada na camada `infrastructure/`.
- Facilidade para suportar múltiplas bancas e editais por meio de `Strategy` e `Ports`.

### Trade-offs
- Maior número inicial de arquivos e interfaces (boilerplate controlado), compensado pela clareza estrutural e segurança na evolução do produto.
