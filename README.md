# Plataforma Agnóstica de Engenharia de Questões e Simulados para Concursos

> Plataforma web de engenharia de questões, análise de editais e geração de simulados para concursos públicos — com base inicial voltada para o **TCE-GO**, mas arquitetada de forma agnóstica para qualquer banca examinadora ou certame.

---

## Visão Pedagógica e de Produto

A plataforma combina uma experiência de estudo inspirada no **NotebookLM** (fontes normativas, cadernos temáticos, referências cruzadas e síntese guiada) com engenharia rigorosa de questões de concurso:

- **Foco em precisão normativa e estilo de banca:** questões estruturadas por disciplina, tópico do edital, nível de dificuldade, banca-alvo e fundamentação jurídica/técnica.
- **Simulados adaptativos e rastreáveis:** geração e correção com justificativa item a item, suporte a fórmulas matemáticas (KaTeX) e histórico de desempenho.
- **Agnosticismo de certame e provedor:** a base inicial atende ao TCE-GO, mas nenhum conceito de domínio é acoplado a uma banca, concurso ou provedor de IA específico.

---

## Arquitetura Limpa (Clean Architecture — Robert C. Martin)

O frontend em `frontend/src/` segue estritamente a **Regra da Dependência** de Robert C. Martin (Uncle Bob): dependências apontam sempre de fora para dentro, garantindo que regras de negócio puras não dependam de frameworks (Next.js, React), UI ou fontes de dados externas.

```text
presentation/  ──▶  application/  ──▶  domain/
                                           ▲
infrastructure/ ───────────────────────────┘ (implementa Ports definidos em domain/)
```

### Camadas em `frontend/src/`

1. **`domain/` (Núcleo de Negócio):**
   - Entidades (`Question`, `ExamSimulation`, `SyllabusTopic`, `StudySource`), Value Objects e Interfaces (**Ports** de repositórios e provedores de geração).
   - Zero dependência de React, Next.js, bibliotecas HTTP ou detalhes de persistência.
2. **`application/` (Casos de Uso e Regras de Orquestração):**
   - Casos de uso da aplicação, **Strategies (GoF)** e **Chains of Responsibility (GoF)**.
   - Orquestra o fluxo entre entidades e portas definidas no domínio.
3. **`infrastructure/` (Adaptadores e Persistência):**
   - Na **Etapa 1 (MVP)**: Fake API, repositórios em memória e adaptadores determinísticos/simulados.
   - Nas **Etapas 2 e 3**: adaptadores HTTP para o backend Python/RAG e conectores LLM **OpenAI-compatible**.
4. **`presentation/` (Interface e Experiência NotebookLM):**
   - Componentes React, hooks de estado, renderização matemática com KaTeX e páginas Next.js (App Router).

---

## Padrões de Projeto (GoF) Previstos

- **Strategy:** encapsulamento de perfis de bancas examinadoras (ex.: Cebraspe Certo/Errado, FGV/FCC múltipla escolha, critérios de penalização e estilo de enunciado) e estratégias de seleção de questões.
- **Chain of Responsibility:** pipeline de validação, sanitização e enriquecimento de questões geradas (verificação estrutural, checagem de gabarito, formatação KaTeX e auditoria de fundamentação).
- **Adapter:** isolamento de clientes HTTP, repositórios em memória (Etapa 1), backend Python/RAG (Etapas 2/3) e conectores LLM OpenAI-compatible sob interfaces de `domain/`.
- **Factory / Builder:** montagem consistente de simulados e cadernos de estudo a partir de filtros de edital.

---

## Conectores LLM Plugáveis (OpenAI-Compatible)

O sistema é projetado para operar com **qualquer provedor compatível com a especificação OpenAI Chat Completions / Embeddings** (ex.: servidores locais via vLLM, Ollama, LM Studio, LiteLLM ou provedores comerciais compatíveis), **sem vínculo ou dependência com Google Cloud** ou SDKs proprietários de um único fornecedor.

A troca de modelo, endpoint (`baseURL`) ou chave ocorre exclusivamente na camada de configuração e adaptadores (`infrastructure/` e futuro `backend/`), mantendo `domain/` e `application/` 100% agnósticos.

---

## Estrutura do Monorepo

```text
/
├── frontend/                 # Aplicação Web Next.js (Etapa 1 - MVP)
│   ├── src/
│   │   ├── app/              # Next.js App Router (entrypoints)
│   │   ├── domain/           # Entidades, Value Objects, Interfaces (Ports)
│   │   ├── application/      # Casos de Uso, Strategies (GoF), Chains
│   │   ├── infrastructure/   # Fake API, Repositórios em Memória, Adapters
│   │   └── presentation/     # UI Estilo NotebookLM, Componentes, Hooks
│   └── tests/
│       ├── unit/             # Testes TDD unitários (Vitest)
│       ├── bdd/              # Features Gherkin (.feature) e Step Definitions (jest-cucumber)
│       └── e2e/              # Testes end-to-end
├── backend/                  # Placeholder documentado para Etapas 2 e 3 (Python / RAG)
├── docs/                     # Decisões Arquiteturais (ADRs)
├── .editorconfig
├── .gitignore
├── LICENSE                   # GNU AGPLv3 - Copyright (c) 2026 Thiago dos Santos Silva Prado
└── README.md
```

---

## Comandos do Frontend (`frontend/`)

```bash
cd frontend
npm run dev        # Servidor de desenvolvimento Next.js
npm run typecheck  # Verificação estrita TypeScript (tsc --noEmit)
npm run lint       # Análise estática ESLint
npm run test       # Execução da suíte TDD/BDD (Vitest + jest-cucumber)
npm run test:watch # Execução contínua dos testes
npm run build      # Build de produção Next.js
```

---

## Comandos - Geral

Comandos para rodar em terminais separados (a partir da raiz LLM-QUIZ-GEN)

1. Backend (FastAPI / Uvicorn):

```bash
cd backend
.\.venv\Scripts\uvicorn.exe src.presentation.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir src
```

(ou sem --reload para depuração pura):

```bash
cd backend
.\.venv\Scripts\uvicorn.exe src.presentation.main:app --host 0.0.0.0 --port 8000
```

1. Frontend (Next.js):

´´´bash
cd frontend
npm.cmd run dev
´´´

1. Servidor LLM (Ollama) — caso precise iniciar novamente:

```bash
powershell -ExecutionPolicy Bypass -File .\local-llm\provision.ps1
`` 

## Licença

Este projeto é distribuído sob a licença **GNU Affero General Public License v3.0 (`AGPL-3.0-only`)**.  
Consulte o arquivo [`LICENSE`](./LICENSE) para o texto integral da licença.

**Copyright (c) 2026 Thiago dos Santos Silva Prado**

