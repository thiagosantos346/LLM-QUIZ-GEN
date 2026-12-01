// SPDX-License-Identifier: AGPL-3.0-only

import {
  AlternativeSet, ExamQuestion, LlmProviderProfile, SyllabusNode,
  type AlternativeLetter, type DistractorJustification, type QuestionImage,
} from "@/domain";

const L = ["A", "B", "C", "D", "E"] as const;
const alts = (texts: readonly string[]) =>
  AlternativeSet.create(texts.map((text, i) => ({ letter: L[i] as AlternativeLetter, text })));

const svg = (body: string, w = 360, h = 200) =>
  `data:image/svg+xml;utf8,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${body}</svg>`
  )}`;

export const MOCK_CIRCUIT_IMAGE: QuestionImage = {
  alt: "Circuito com fonte de 12 volts e dois resistores em série",
  src: svg(
    `<rect width="360" height="200" fill="#f8fafc"/><rect x="40" y="40" width="280" height="120" fill="none" stroke="#1e293b" stroke-width="3"/>` +
      `<circle cx="40" cy="100" r="14" fill="#fff" stroke="#1e293b" stroke-width="3"/><text x="34" y="105" font-size="14">V</text>` +
      `<rect x="120" y="30" width="50" height="20" fill="#fde68a" stroke="#1e293b"/><text x="135" y="45" font-size="12">R1</text>` +
      `<rect x="220" y="30" width="50" height="20" fill="#fde68a" stroke="#1e293b"/><text x="235" y="45" font-size="12">R2</text>`
  ),
};

export const MOCK_BAR_CHART_IMAGE: QuestionImage = {
  alt: "Gráfico de barras com a produção de 2020 a 2023",
  src: svg(
    `<rect width="360" height="200" fill="#f8fafc"/>` +
      [40, 80, 60, 120].map((h, i) => `<rect x="${50 + i * 70}" y="${170 - h}" width="40" height="${h}" fill="#4f46e5"/>`).join("") +
      [2020, 2021, 2022, 2023].map((y, i) => `<text x="${50 + i * 70}" y="188" font-size="12">${y}</text>`).join("")
  ),
};

export const SYLLABUS_TREE: readonly SyllabusNode[] = [
  new SyllabusNode({ id: "cf", title: "Direito Constitucional", children: [
    new SyllabusNode({ id: "cf-ce", title: "Controle Externo e Tribunais de Contas" }),
    new SyllabusNode({ id: "cf-fed", title: "Organização do Estado" }),
  ] }),
  new SyllabusNode({ id: "da", title: "Direito Administrativo", children: [
    new SyllabusNode({ id: "da-atos", title: "Atos Administrativos" }),
    new SyllabusNode({ id: "da-lic", title: "Licitações e Contratos (Lei 14.133)" }),
  ] }),
  new SyllabusNode({ id: "rl", title: "Raciocínio Lógico e Matemática", children: [
    new SyllabusNode({ id: "rl-calc", title: "Funções e Limites" }),
    new SyllabusNode({ id: "rl-fin", title: "Matemática Financeira" }),
    new SyllabusNode({ id: "rl-prob", title: "Probabilidade" }),
  ] }),
  new SyllabusNode({ id: "pt", title: "Língua Portuguesa", children: [
    new SyllabusNode({ id: "pt-int", title: "Interpretação de Texto" }),
  ] }),
  new SyllabusNode({ id: "ci", title: "Ciências da Natureza", children: [
    new SyllabusNode({ id: "ci-fis", title: "Eletricidade" }),
  ] }),
];

const base = { organ: "TCE-GO", role: "Analista de Controle Externo" };

export const seedQuestions = (): ExamQuestion[] => [
  ExamQuestion.create({
    ...base, id: "fcc-2023-rl-1", board: "FCC", year: 2023, discipline: "Raciocínio Lógico",
    topicIds: ["rl-calc"], status: "reviewed",
    statement: "O valor de $\\lim_{x\\to 2}\\frac{x^2-4}{x-2}$ é igual a:",
    alternatives: alts(["0", "2", "4", "8", "não existe"]), answer: "C",
    explanation: "Fatorando, $\\frac{(x-2)(x+2)}{x-2}=x+2$, que tende a $4$.",
  }),
  ExamQuestion.create({
    ...base, id: "fcc-2022-rl-2", board: "FCC", year: 2022, discipline: "Matemática Financeira",
    topicIds: ["rl-fin"], status: "reviewed",
    statement:
      "Um capital de 10.000 reais foi aplicado a juros compostos de $2\\%$ ao mês durante 3 meses. O montante, pela fórmula $M=C(1+i)^n$, é, em reais, aproximadamente:",
    alternatives: alts(["10.600,00", "10.612,08", "10.620,00", "10.650,00", "10.700,00"]), answer: "B",
    explanation: "$M = 10000 \\cdot 1{,}02^3 = 10612{,}08$.",
  }),
  ExamQuestion.create({
    ...base, id: "fgv-2024-da-1", board: "FGV", year: 2024, discipline: "Direito Administrativo",
    topicIds: ["da-lic", "da-atos"], status: "approved",
    associatedText:
      "A Prefeitura de Alfa pretende contratar obra de engenharia de grande vulto. Observe a tabela:\n\n| Modalidade | Objeto típico | Critério |\n|---|---|---|\n| Pregão | Bens e serviços comuns | Menor preço ou maior desconto |\n| Concorrência | Obras e serviços especiais | Vários critérios |\n| Diálogo competitivo | Objetos inovadores | Melhor técnica |",
    statement:
      "Considerando a Lei nº 14.133/2021 e o texto, a modalidade adequada para a contratação de obra de grande vulto com solução já consolidada no mercado é:",
    alternatives: alts([
      "o pregão, por tratar-se de objeto padronizável pelo mercado.",
      "a concorrência, por admitir obras e serviços especiais de engenharia.",
      "o diálogo competitivo, por envolver elevado valor contratual.",
      "a dispensa de licitação, em razão do grande vulto da obra.",
      "o concurso, voltado à escolha de trabalho técnico ou artístico.",
    ]),
    answer: "B", explanation: "Obras e serviços especiais de engenharia exigem concorrência.",
  }),
  ExamQuestion.create({
    ...base, id: "fgv-2023-rl-3", board: "FGV", year: 2023, discipline: "Raciocínio Lógico",
    topicIds: ["rl-prob", "rl-calc"], status: "reviewed",
    associatedText: "| Resultado | Probabilidade |\n|---|---|\n| Aprovado | $0{,}6$ |\n| Reprovado | $0{,}4$ |",
    statement:
      "Dois candidatos independentes realizam a prova, cada um com a probabilidade de aprovação da tabela. A probabilidade $P$ de que **exatamente um** seja aprovado é:",
    alternatives: alts(["$0{,}24$", "$0{,}36$", "$0{,}48$", "$0{,}52$", "$0{,}60$"]), answer: "C",
    explanation: "$P = 2 \\cdot 0{,}6 \\cdot 0{,}4 = 0{,}48$.",
  }),
  ExamQuestion.create({
    ...base, id: "cebraspe-2024-ce-1", board: "CEBRASPE", year: 2024, discipline: "Direito Constitucional",
    topicIds: ["cf-ce", "cf"], status: "approved",
    statement:
      "O controle externo da Administração Pública, a cargo do Poder Legislativo, será exercido com o auxílio do Tribunal de Contas, órgão que integra a estrutura do Poder Legislativo.",
    alternatives: alts(["Certo", "Errado"]), answer: "B",
    explanation: "Os Tribunais de Contas auxiliam o Legislativo, mas não integram sua estrutura (ADI 4190).",
  }),
  ExamQuestion.create({
    ...base, id: "cebraspe-2023-da-1", board: "CEBRASPE", year: 2023, discipline: "Direito Administrativo",
    topicIds: ["da-atos"], status: "reviewed",
    statement: "Os atos administrativos gozam de presunção relativa de legitimidade e veracidade.",
    alternatives: alts(["Certo", "Errado"]), answer: "A",
  }),
  ExamQuestion.create({
    id: "verbena-2024-pt-1", board: "Instituto Verbena", year: 2024, organ: "Prefeitura de Goiânia",
    role: "Assistente Administrativo", discipline: "Língua Portuguesa", topicIds: ["pt-int"], status: "extracted",
    associatedText: "“A pressa é inimiga da perfeição, mas a demora raramente é amiga da eficiência.”",
    statement: "No trecho, a conjunção “mas” estabelece com a oração anterior uma relação de:",
    alternatives: alts(["adição", "oposição", "conclusão", "explicação"]), answer: "B",
  }),
  ExamQuestion.create({
    id: "enem-2023-fis-1", board: "ENEM", year: 2023, organ: "INEP", role: "Candidato", discipline: "Física",
    topicIds: ["ci-fis", "rl-calc"], status: "approved",
    associatedText: "Em um circuito, uma fonte de 12 V alimenta dois resistores em série, $R_1 = 4\\,\\Omega$ e $R_2 = 2\\,\\Omega$.",
    statement: "Com base na figura, a corrente elétrica que percorre o circuito, em ampères, é:",
    images: [MOCK_CIRCUIT_IMAGE],
    alternatives: alts(["$1$", "$2$", "$3$", "$6$", "$12$"]), answer: "B",
    explanation: "$i = \\frac{V}{R_1+R_2} = \\frac{12}{6} = 2\\,A$.",
  }),
  ExamQuestion.create({
    id: "enem-2022-mat-1", board: "ENEM", year: 2022, organ: "INEP", role: "Candidato", discipline: "Matemática",
    topicIds: ["rl-calc"], status: "extracted",
    statement: "O gráfico mostra a produção anual de uma fábrica. O maior crescimento percentual ocorreu entre:",
    images: [MOCK_BAR_CHART_IMAGE],
    alternatives: alts(["2020 e 2021", "2021 e 2022", "2022 e 2023", "2020 e 2022", "2021 e 2023"]), answer: "C",
  }),
  // Generated items with anti-bias metadata (one clean, one flawed)
  ExamQuestion.create({
    ...base, id: "gen-seed-1", board: "FGV", year: 2025, discipline: "Direito Administrativo",
    topicIds: ["da-atos"], status: "generated", origin: "generated",
    statement: "A revogação de ato administrativo discricionário por razões de conveniência e oportunidade:",
    alternatives: alts([
      "produz efeitos retroativos (ex tunc) em relação a terceiros.",
      "produz efeitos prospectivos (ex nunc), respeitados direitos adquiridos.",
      "depende de provimento judicial prévio para ser válida.",
      "alcança atos vinculados que se tornaram inconvenientes.",
      "é privativa do Poder Judiciário no controle de legalidade.",
    ]),
    answer: "B",
  }),
  ExamQuestion.create({
    ...base, id: "gen-seed-2", board: "FCC", year: 2025, discipline: "Direito Constitucional",
    topicIds: ["cf-ce"], status: "generated", origin: "generated",
    statement: "Sobre o Tribunal de Contas da União, assinale a alternativa correta.",
    alternatives: alts([
      "Nunca julga contas de administradores.",
      "Julga as contas dos administradores e demais responsáveis por dinheiros, bens e valores públicos da administração direta e indireta, inclusive fundações e sociedades instituídas e mantidas pelo Poder Público.",
      "Sempre se subordina ao Poder Executivo.",
      "Apenas emite pareceres não vinculantes.",
      "Jamais fiscaliza recursos repassados a municípios.",
    ]),
    answer: "B",
  }),
  // Questões TI (TCE-GO Cargo B02)
  ExamQuestion.create({
    id: "ti-agentic-mcp-1", board: "FGV", year: 2025, organ: "TCE-GO", role: "Técnico de Controle Externo - TI",
    discipline: "Engenharia de Software Assistida por Inteligência Artificial e Sistemas Agentivos",
    topicIds: ["tce-ti-engenharia-de-software-assistida-por-inteligen"], status: "approved",
    statement:
      "Em sistemas agentivos de desenvolvimento, o **Model Context Protocol (MCP)** tem como finalidade principal:",
    alternatives: alts([
      "substituir o protocolo HTTP/3 na comunicação entre navegadores e bancos relacionais.",
      "padronizar a interoperabilidade entre agentes de IA e fontes de contexto ou ferramentas externas.",
      "compilar código TypeScript diretamente em instruções nativas de GPU.",
      "eliminar a necessidade de validação humana e testes automatizados em pipelines CI/CD.",
      "criptografar chaves privadas em repositórios Git públicos.",
    ]),
    answer: "B",
    explanation: "O MCP padroniza como modelos e agentes se conectam a servidores de ferramentas, recursos e prompts.",
  }),
  ExamQuestion.create({
    id: "ti-gov-cobit-1", board: "FCC", year: 2024, organ: "TCE-GO", role: "Técnico de Controle Externo - TI",
    discipline: "Governança de Tecnologia da Informação",
    topicIds: ["tce-ti-governanca-de-tecnologia-da-informacao"], status: "approved",
    statement:
      "Considerando o COBIT 2019 e a Lei nº 14.133/2021 aplicada às contratações de TIC no setor público, é correto afirmar que:",
    alternatives: alts([
      "o COBIT 2019 possui força de lei federal e dispensa o Estudo Técnico Preliminar.",
      "a governança de TI busca alinhar decisões de tecnologia aos objetivos institucionais e gerenciar riscos.",
      "a contratação de software sob encomenda é sempre inexigível de licitação.",
      "o PDTI substitui integralmente o termo de referência na fase externa da licitação.",
      "a ITIL v4 proíbe o uso de metodologias ágeis na entrega de serviços.",
    ]),
    answer: "B",
    explanation: "Governança de TI (COBIT 2019 / ISO 38500) orienta o alinhamento estratégico e a gestão de riscos; a Lei 14.133 exige planejamento formal.",
  }),
  ExamQuestion.create({
    id: "ti-sec-owasp-1", board: "CEBRASPE", year: 2025, organ: "TCE-GO", role: "Técnico de Controle Externo - TI",
    discipline: "Segurança da Informação",
    topicIds: ["tce-ti-seguranca-da-informacao", "tce-ti-legislacao-aplicada-a-tecnologia-da-informacao"], status: "approved",
    statement:
      "A aplicação dos princípios de privacy by design e minimização de dados, previstos na LGPD (Lei nº 13.709/2018), contribui para reduzir a superfície de exposição em incidentes de segurança contemplados no OWASP Top 10.",
    alternatives: alts(["Certo", "Errado"]), answer: "A",
    explanation: "Coletar apenas os dados estritamente necessários desde a concepção reduz o impacto de vazamentos e falhas de controle de acesso.",
  }),
  ExamQuestion.create({
    id: "ti-db-postgres-1", board: "FGV", year: 2024, organ: "TCE-GO", role: "Técnico de Controle Externo - TI",
    discipline: "Banco de Dados",
    topicIds: ["tce-ti-banco-de-dados"], status: "approved",
    statement:
      "No PostgreSQL, a propriedade **ACID** que garante que os efeitos de uma transação confirmada (`COMMIT`) permaneçam salvos mesmo após falha de energia é a:",
    alternatives: alts(["Atomicidade.", "Consistência.", "Durabilidade.", "Isolamento.", "Normalização."]),
    answer: "C",
    explanation: "Durabilidade assegura a persistência permanente após o commit (via WAL no PostgreSQL).",
  }),
  ExamQuestion.create({
    id: "ti-devops-k8s-1", board: "Instituto Verbena", year: 2024, organ: "TCE-GO", role: "Técnico de Controle Externo - TI",
    discipline: "DevOps, Plataforma de Desenvolvimento e Engenharia de Entrega",
    topicIds: ["tce-ti-devops-plataforma-de-desenvolvimento-e-engenh"], status: "approved",
    statement:
      "Em observabilidade de aplicações em containers Kubernetes, os três pilares clássicos de telemetria são:",
    alternatives: alts([
      "branches, tags e commits.",
      "métricas, logs e traces.",
      "containers, imagens e volumes.",
      "triggers, views e procedures.",
    ]),
    answer: "B",
    explanation: "Métricas, logs e traces formam a base da observabilidade moderna.",
  }),
];

export const SEED_JUSTIFICATIONS: Readonly<Record<string, readonly DistractorJustification[]>> = {
  "fcc-2023-rl-1": [
    { letter: "A", cognitiveError: "Substituição direta", rationale: "Substituir $x=2$ sem fatorar gera $0/0$ interpretado como zero." },
    { letter: "B", cognitiveError: "Confusão com o ponto", rationale: "Confunde o valor do limite com o ponto de aproximação." },
    { letter: "D", cognitiveError: "Erro de produto", rationale: "Calcula $2\\cdot 4$ ao invés de $2+2$." },
    { letter: "E", cognitiveError: "Indeterminação mal interpretada", rationale: "Trata $0/0$ como inexistência do limite." },
  ],
  "fgv-2023-rl-3": [
    { letter: "A", cognitiveError: "Produto simples", rationale: "Calcula apenas $0{,}6\\cdot 0{,}4$, esquecendo as duas ordens possíveis." },
    { letter: "B", cognitiveError: "Ambos aprovados", rationale: "Calcula $0{,}6^2$, probabilidade de ambos aprovados." },
    { letter: "D", cognitiveError: "Complemento incorreto", rationale: "Usa $1-0{,}48$." },
    { letter: "E", cognitiveError: "Soma indevida", rationale: "Soma $0{,}6$ com ela mesma ignorando independência." },
  ],
  "gen-seed-1": [
    { letter: "A", cognitiveError: "Confusão revogação x anulação", rationale: "Atribui à revogação o efeito retroativo da anulação." },
    { letter: "C", cognitiveError: "Judicialização indevida", rationale: "Confunde autotutela administrativa com tutela judicial." },
    { letter: "D", cognitiveError: "Extensão indevida", rationale: "Atos vinculados não admitem juízo de conveniência." },
    { letter: "E", cognitiveError: "Confusão de competência", rationale: "Judiciário anula, não revoga, atos de outros Poderes." },
  ],
  "gen-seed-2": [
    { letter: "A", cognitiveError: "Absolutização", rationale: "Negação absoluta de competência expressa no art. 71, II." },
    { letter: "C", cognitiveError: "Subordinação equivocada", rationale: "Confunde auxílio ao Legislativo com subordinação ao Executivo." },
    { letter: "D", cognitiveError: "Redução de competência", rationale: "Ignora decisões com eficácia de título executivo." },
    { letter: "E", cognitiveError: "Absolutização", rationale: "Esquece a fiscalização de recursos federais repassados." },
  ],
  "ti-db-postgres-1": [
    { letter: "A", cognitiveError: "Confusão entre conceitos correlatos", rationale: "Atomicidade trata de tudo-ou-nada, não de persistência pós-falha." },
    { letter: "B", cognitiveError: "Confusão entre conceitos correlatos", rationale: "Consistência preserva invariantes do banco, não durabilidade física." },
    { letter: "D", cognitiveError: "Confusão entre conceitos correlatos", rationale: "Isolamento controla concorrência entre transações." },
    { letter: "E", cognitiveError: "Extrapolação de escopo", rationale: "Normalização é técnica de modelagem, não propriedade ACID." },
  ],
  "ti-gov-cobit-1": [
    { letter: "A", cognitiveError: "Extrapolação de escopo", rationale: "COBIT é framework de boas práticas, não norma legal vinculante." },
    { letter: "C", cognitiveError: "Inversão de exceção legal", rationale: "A regra na Lei 14.133/2021 é licitar, não inexigibilidade." },
    { letter: "D", cognitiveError: "Inversão de exceção legal", rationale: "O PDTI é instrumento de planejamento estratégico, não substitui o TR." },
    { letter: "E", cognitiveError: "Absolutização", rationale: "A ITIL v4 integra-se com abordagens ágeis e DevOps." },
  ],
};

export const seedProviderProfiles = (): LlmProviderProfile[] => [
  LlmProviderProfile.create({
    id: "prof-openrouter", name: "OpenRouter (free)", kind: "openrouter", baseUrl: "https://openrouter.ai/api/v1",
    apiKey: "", modelId: "meta-llama/llama-3.3-70b-instruct:free", role: "generator",
  }),
  LlmProviderProfile.create({
    id: "prof-groq", name: "Groq", kind: "groq", baseUrl: "https://api.groq.com/openai/v1",
    apiKey: "", modelId: "llama-3.3-70b-versatile", role: "auditor",
  }),
  LlmProviderProfile.create({
    id: "prof-ollama", name: "Ollama local", kind: "ollama", baseUrl: "http://127.0.0.1:11434/v1",
    apiKey: "", modelId: "deepseek-r1:1.5b", role: "blind_solver",
  }),
];
