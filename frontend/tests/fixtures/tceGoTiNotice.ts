// SPDX-License-Identifier: AGPL-3.0-only

import { SyllabusExtractorService } from "@/application";
import { ExamAttemptRecord, PublicNotice } from "@/domain";

export const TCE_GO_TI_RAW_TEXT = `CONHECIMENTOS ESPECÍFICOS PARA O CARGO B02 – TÉCNICO DE CONTROLE EXTERNO – ESPECIALIDADE:
TECNOLOGIA DA INFORMAÇÃO
Engenharia de Software
Fundamentos da engenharia de software; ciclo de vida de software; abordagens de ciclo de vida preditiva, iterativa, incremental e adaptativa/ágil, inclusive suas combinações. Abordagens, métodos e frameworks ágeis: Scrum, Kanban, Lean Software Development e Extreme Programming (XP). Levantamento, especificação, análise, validação e gerenciamento de requisitos funcionais e não funcionais; histórias de usuário, casos de uso e critérios de aceite. Arquitetura de software: padrões arquiteturais, arquitetura em camadas, orientada a serviços (SOA), microsserviços e orientada a eventos; princípios SOLID, DRY, KISS e YAGNI; coesão e acoplamento. Modelagem de sistemas e processos com UML e BPMN. Padrões de projeto de software (Design Patterns), incluindo padrões criacionais, estruturais e comportamentais. Qualidade de software: desempenho, escalabilidade, disponibilidade, confiabilidade e manutenibilidade. Testes de software: unitários, de integração, funcionais, de regressão, de carga e de estresse; testes automatizados. Revisão de código e refatoração; dívida técnica.
Desenvolvimento de Sistemas
Algoritmos, lógica de programação e estruturas de dados. Programação orientada a objetos e programação funcional. Programação em Java (conceitos básicos). Programação em JavaScript e no ambiente Node.js. Desenvolvimento front-end com React. Programação em Python para automação e desenvolvimento back-end. Desenvolvimento de APIs RESTful; conceitos de GraphQL e WebSockets; formatos JSON e XML. Autenticação, identidade e autorização: OAuth 2.0, OpenID Connect (OIDC) 1.0; tokens e claims; JSON Web Token (JWT). Desenvolvimento web: HTML5, CSS3 e TypeScript. Controle de versão com Git. Documentação de APIs (OpenAPI/Swagger). Gerenciamento de dependências, empacotamento e publicação de aplicações.
Engenharia de Software Assistida por Inteligência Artificial e Sistemas Agentivos
Fundamentos da inteligência artificial aplicada ao desenvolvimento de software; modelos de linguagem de grande porte (Large Language Models – LLMs). Programação baseada em intenção (Intent-Based Programming) e desenvolvimento orientado a linguagem natural. Engenharia de contexto e engenharia de prompts aplicadas ao desenvolvimento de software. Sistemas agentivos de desenvolvimento: arquitetura e funcionamento de assistentes de codificação em interfaces de terminal (CLI) e integradas a IDE, a exemplo de agentes de codificação como Claude Code e Antigravity CLI, entre ferramentas correlatas ou funcionalmente equivalentes. Ciclo agentivo de desenvolvimento: descoberta e coleta de contexto; planejamento e tomada de decisão; execução de ações em sistema de arquivos e comandos de shell; verificação autônoma de resultados e mecanismos de autocorreção (self-healing). Geração, revisão, documentação e depuração de código assistidas por IA; geração de testes. Gestão de contexto e memória; recuperação aumentada por geração (Retrieval-Augmented Generation – RAG) e bancos vetoriais. Protocolos de interoperabilidade entre agentes e ferramentas, como o Model Context Protocol (MCP). Extensibilidade e automação de fluxos de trabalho especializados (skills e tool use). Avaliação da qualidade do código produzido por IA; alucinações e validação de resultados; segurança, privacidade, propriedade intelectual e ética no desenvolvimento assistido por IA.
DevOps, Plataforma de Desenvolvimento e Engenharia de Entrega
Integração, entrega e implantação contínuas (CI/CD); pipelines de desenvolvimento; automação de build e de testes. Infraestrutura como código e gerenciamento de configuração. Observabilidade e monitoramento de sistemas: métricas, logs e traces; telemetria, instrumentação, correlação de eventos, alertas e acompanhamento de indicadores técnicos de aplicações e infraestrutura. Controle de versão distribuído com Git; plataformas de hospedagem, colaboração e automação baseadas em Git, incluindo GitHub e GitLab; estratégias de branching, incluindo Git Flow e trunk-based development; pull requests/merge requests e revisão de código. Conteinerização: Docker e Docker Compose; orquestração de containers com Kubernetes. Ambientes de desenvolvimento, homologação e produção. Automação de pipelines: GitHub Actions, GitLab CI/CD, Jenkins e ferramentas correlatas.
Banco de Dados
Modelagem de dados: modelo entidade-relacionamento, normalização e desnormalização. Linguagem SQL; álgebra relacional; transações e propriedades ACID. Índices e otimização de consultas. Procedures, triggers e views. Bancos relacionais: administração e otimização de PostgreSQL e Oracle Database. Bancos de dados NoSQL: modelos orientados a documentos, chave-valor, famílias de colunas (wide-column) e grafos; características, casos de uso e conceitos gerais; tecnologias como MongoDB e Redis. Noções de bancos de dados vetoriais aplicados à IA (embeddings). Replicação, backup e recuperação; alta disponibilidade. Segurança e governança de dados.
Inteligência Artificial, Ciência de Dados e Automação
Fundamentos da inteligência artificial. Aprendizado de máquina: aprendizado supervisionado, não supervisionado e por reforço. Redes neurais artificiais e noções de deep learning. Processamento de linguagem natural. Inteligência artificial generativa: conceitos e aplicações. Agentes inteligentes e modelos multimodais. Engenharia de prompts e de contexto; recuperação aumentada por geração (RAG). Aplicações práticas de IA em sistemas de informação e automação de processos. Ética em inteligência artificial: IA responsável, explicabilidade e governança de IA; LGPD aplicada à IA. Fundamentos de ciência de dados: coleta, preparação, limpeza, transformação, exploração e análise de dados; noções de estatística aplicada e avaliação de modelos; fundamentos de Big Data, processamento distribuído e características de volume, velocidade e variedade dos dados. Estratégia Brasileira de Inteligência Artificial.
Segurança da Informação
Princípios da segurança da informação: confidencialidade, integridade, disponibilidade, autenticidade e não repúdio. Gestão de riscos, de vulnerabilidades e de incidentes de segurança. Classificação da informação. Controle de acesso: autenticação, autorização e gestão de identidades (IAM). Criptografia simétrica e assimétrica; infraestrutura de chaves públicas; certificados e assinatura digital. Segurança em aplicações: OWASP Top 10:2025; boas práticas de codificação segura (DevSecOps); segurança em APIs, em containers e em ambientes de nuvem. Backup, continuidade de negócios e recuperação de desastres. Malware, ransomware, phishing e engenharia social. Firewalls, antivírus, IDS/IPS; testes de invasão e análise de vulnerabilidades. Conceito de Zero Trust. Família de normas ABNT NBR ISO/IEC 27000 (gestão da segurança da informação).
Sistemas Operacionais, Redes e Computação em Nuvem
Sistemas operacionais Windows e Linux: administração básica; gerenciamento de processos, memória e sistemas de arquivos. Comandos básicos de shell (Linux) e do Windows PowerShell; automação por scripts. Serviços de diretório: Active Directory e LDAP. Virtualização e containers. Redes de computadores: arquitetura TCP/IP, endereçamento IPv4 e IPv6, DNS e DHCP; protocolos HTTP/2, HTTP/3 e HTTPS, SMTP, FTP e SSH; VPN, balanceamento de carga, proxies e firewalls; noções de redes sem fio. Computação em nuvem: modelos IaaS, PaaS e SaaS; computação serverless; escalabilidade e alta disponibilidade; integração entre ambientes locais e nuvem; monitoramento de infraestrutura.
Governança de Tecnologia da Informação
Governança de TI: estratégia e alinhamento com os objetivos institucionais. Gestão de serviços de TI: catálogo de serviços, gerenciamento de incidentes, problemas, mudanças e configuração. Gestão de portfólio e de ativos de TI; continuidade de serviços. Boas práticas e modelos de referência: COBIT 2019, ITIL v4 e ISO/IEC 38500:2024. Gestão de projetos: fundamentos do PMBOK 8ª edição e de métodos ágeis aplicados a projetos de TI. Contratação de soluções de tecnologia da informação e comunicação (Lei nº 14.133/2021 aplicada às contratações de TIC). Governo digital e transformação digital no setor público: Lei nº 14.129/2021 (Lei do Governo Digital); Estratégia Nacional de Governo Digital – ENGD 2024–2027, instituída pelo Decreto nº 12.069/2024, consideradas suas recomendações e atualizações vigentes.
Legislação Aplicada à Tecnologia da Informação
Aplicação técnica da Lei Geral de Proteção de Dados Pessoais (Lei nº 13.709/2018) no desenvolvimento e na operação de sistemas: privacy by design e by default, minimização de dados, anonimização e pseudonimização. Marco Civil da Internet (Lei nº 12.965/2014): princípios de neutralidade de rede, proteção de dados e guarda de registros de conexão e de acesso. Requisitos de segurança da informação em contratações de soluções de TIC. Certificação digital e sua aplicação em sistemas informatizados. Lei Complementar estadual nº 205, de 19 de maio de 2025. Normativos e instrumentos institucionais do Tribunal de Contas do Estado de Goiás relacionados à governança, ao planejamento, à segurança da informação e à tecnologia da informação: Resolução Normativa nº 13/2016, que institui o Comitê Estratégico de Tecnologia da Informação (CETI), considerando seu texto compilado; Resolução Administrativa nº 14/2024, que dispõe sobre a Política de Governança Organizacional; Resolução Administrativa nº 17/2024, que dispõe sobre a Política de Segurança da Informação; Resolução Administrativa nº 14/2025, no que se refere à estrutura e às competências da Diretoria de Tecnologia da Informação e de suas unidades vinculadas; Plano Diretor de Tecnologia da Informação (PDTI) 2025–2026, aprovado pela Ordem de Serviço nº 001/2025-CETI.
Língua Inglesa (Leitura Técnica)
Compreensão de textos técnicos e científicos em língua inglesa relacionados à tecnologia da informação. Estratégias de leitura: identificação da ideia principal e localização de informações específicas. Vocabulário técnico da área de Tecnologia da Informação. Interpretação de manuais, documentação de software, artigos técnicos e documentação de APIs.`;

export const seedPublicNotices = (): PublicNotice[] => [
  PublicNotice.create({
    id: "edital-tce-go-ti",
    title: "TCE GO - TI",
    rawText: TCE_GO_TI_RAW_TEXT,
    extractedNodes: new SyllabusExtractorService().extract(TCE_GO_TI_RAW_TEXT, "tce-ti"),
    createdAt: "2026-11-01T10:00:00.000Z",
  }),
];

export const seedExamAttempts = (): ExamAttemptRecord[] => [
  ExamAttemptRecord.create({
    id: "att-seed-1",
    editalId: "edital-tce-go-ti",
    editalTitle: "TCE GO - TI",
    board: "FGV",
    finishedAt: "2026-11-20T14:30:00.000Z",
    durationSeconds: 540,
    questionResults: [
      {
        questionId: "ti-agentic-mcp-1",
        topicIds: ["tce-ti-engenharia-de-software-assistida-por-inteligen"],
        board: "FGV",
        chosen: "B",
        correct: "B",
        isCorrect: true,
      },
      {
        questionId: "ti-db-postgres-1",
        topicIds: ["tce-ti-banco-de-dados"],
        board: "FGV",
        chosen: "A",
        correct: "C",
        isCorrect: false,
        cognitiveError: "Confusão entre conceitos correlatos",
        distractorRationale: "Confunde atomicidade com durabilidade nas propriedades ACID.",
      },
      {
        questionId: "ti-gov-cobit-1",
        topicIds: ["tce-ti-governanca-de-tecnologia-da-informacao"],
        board: "FCC",
        chosen: "D",
        correct: "B",
        isCorrect: false,
        cognitiveError: "Inversão de exceção legal",
        distractorRationale: "Inverte a regra da Lei 14.133/2021 sobre contratação de TIC.",
      },
      {
        questionId: "ti-sec-owasp-1",
        topicIds: ["tce-ti-seguranca-da-informacao"],
        board: "CEBRASPE",
        chosen: "A",
        correct: "A",
        isCorrect: true,
      },
    ],
    breakdownByTopic: [
      { topicId: "tce-ti-engenharia-de-software-assistida-por-inteligen", topicTitle: "Engenharia de Software Assistida por IA e Sistemas Agentivos", total: 1, correct: 1, accuracyPercentage: 100 },
      { topicId: "tce-ti-seguranca-da-informacao", topicTitle: "Segurança da Informação", total: 1, correct: 1, accuracyPercentage: 100 },
      { topicId: "tce-ti-banco-de-dados", topicTitle: "Banco de Dados", total: 1, correct: 0, accuracyPercentage: 0 },
      { topicId: "tce-ti-governanca-de-tecnologia-da-informacao", topicTitle: "Governança de Tecnologia da Informação", total: 1, correct: 0, accuracyPercentage: 0 },
    ],
    distractorErrors: [
      { cognitiveError: "Confusão entre conceitos correlatos", count: 1 },
      { cognitiveError: "Inversão de exceção legal", count: 1 },
    ],
  }),
  ExamAttemptRecord.create({
    id: "att-seed-2",
    editalId: "edital-tce-go-ti",
    editalTitle: "TCE GO - TI",
    board: "FCC",
    finishedAt: "2026-11-25T18:10:00.000Z",
    durationSeconds: 420,
    questionResults: [
      {
        questionId: "ti-db-postgres-1",
        topicIds: ["tce-ti-banco-de-dados"],
        board: "FGV",
        chosen: "C",
        correct: "C",
        isCorrect: true,
      },
      {
        questionId: "ti-devops-k8s-1",
        topicIds: ["tce-ti-devops-plataforma-de-desenvolvimento-e-engenh"],
        board: "Instituto Verbena",
        chosen: "B",
        correct: "B",
        isCorrect: true,
      },
      {
        questionId: "ti-gov-cobit-1",
        topicIds: ["tce-ti-governanca-de-tecnologia-da-informacao"],
        board: "FCC",
        chosen: "A",
        correct: "B",
        isCorrect: false,
        cognitiveError: "Extrapolação de escopo",
        distractorRationale: "Atribui ao COBIT 2019 função normativa vinculante que pertence à legislação.",
      },
    ],
    breakdownByTopic: [
      { topicId: "tce-ti-banco-de-dados", topicTitle: "Banco de Dados", total: 1, correct: 1, accuracyPercentage: 100 },
      { topicId: "tce-ti-devops-plataforma-de-desenvolvimento-e-engenh", topicTitle: "DevOps, Plataforma de Desenvolvimento e Engenharia de Entrega", total: 1, correct: 1, accuracyPercentage: 100 },
      { topicId: "tce-ti-governanca-de-tecnologia-da-informacao", topicTitle: "Governança de Tecnologia da Informação", total: 1, correct: 0, accuracyPercentage: 0 },
    ],
    distractorErrors: [
      { cognitiveError: "Extrapolação de escopo", count: 1 },
    ],
  }),
];
