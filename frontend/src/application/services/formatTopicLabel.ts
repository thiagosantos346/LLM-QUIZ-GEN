// SPDX-License-Identifier: AGPL-3.0-only

const LOWER_PREPOSITIONS = new Set([
  "de", "da", "do", "das", "dos", "e", "ou", "em", "na", "no", "nas", "nos", "para", "com", "por", "a", "o", "as", "os",
]);

const ACRONYMS = new Set([
  "ti", "ia", "sql", "nosql", "lgpd", "tce", "go", "sc", "trf", "trt", "stj", "stf", "cnj", "adm", "rh", "bi", "dw", "etl", "api", "rest", "soap", "xml", "json", "uml", "bpmn", "devops", "itil", "cobit", "pmbok", "pdti", "pnrs", "tcp", "ip", "http", "dns", "vpn", "vlan",
]);

const PT_ACCENT_HINTS: Readonly<Record<string, string>> = {
  nocoes: "Noções",
  administracao: "Administração",
  publica: "Pública",
  publico: "Público",
  legislacao: "Legislação",
  lingua: "Língua",
  matematica: "Matemática",
  raciocinio: "Raciocínio",
  logico: "Lógico",
  informacao: "Informação",
  seguranca: "Segurança",
  governanca: "Governança",
  gestao: "Gestão",
  inteligencia: "Inteligência",
  ciencia: "Ciência",
  automacao: "Automação",
  computacao: "Computação",
  orcamento: "Orçamento",
  orcamentaria: "Orçamentária",
  contabilidade: "Contabilidade",
  etica: "Ética",
  estatistica: "Estatística",
  juridico: "Jurídico",
  constituicao: "Constituição",
  organica: "Orgânica",
  licitacoes: "Licitações",
  licitacao: "Licitação",
};

const RAW_SLUG_RE = /^(?:edital-[a-z0-9]+-[a-z0-9]+-|[a-z0-9]+(?:-[a-z0-9]+){2,})$/i;

/**
 * Resolves a human-friendly topic label from a topic ID or stored title.
 * 1. Exact lookup in `topicTitles` map (across default tree + all notices);
 * 2. Fallback humanizer if the value is still a raw slug (e.g. `edital-mxf97erk-9sik-nocoes-de-administracao-publica-9`).
 */
export function formatTopicLabel(
  idOrTitle: string,
  topicTitles?: ReadonlyMap<string, string>
): string {
  const mapped = topicTitles?.get(idOrTitle);
  if (mapped && mapped.trim()) return mapped.trim();

  const trimmed = idOrTitle.trim();
  if (!trimmed) return "Tópico Geral";
  if (!RAW_SLUG_RE.test(trimmed)) return trimmed;

  // Strip `edital-<ts>-<rand>-` prefix and trailing numeric child index `-9`
  const stripped = trimmed
    .replace(/^edital-[a-z0-9]+-[a-z0-9]+-/i, "")
    .replace(/-\d+$/, "");

  const words = stripped.split("-").filter(Boolean);
  if (words.length === 0) return trimmed;

  return words
    .map((w, idx) => {
      const low = w.toLowerCase();
      if (ACRONYMS.has(low)) return low.toUpperCase();
      if (idx > 0 && LOWER_PREPOSITIONS.has(low)) return low;
      const accented = PT_ACCENT_HINTS[low];
      if (accented) return accented;
      return low.charAt(0).toUpperCase() + low.slice(1);
    })
    .join(" ");
}
