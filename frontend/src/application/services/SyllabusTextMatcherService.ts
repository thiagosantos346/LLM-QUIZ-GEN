// SPDX-License-Identifier: AGPL-3.0-only

import { SyllabusNode } from "@/domain";

export interface SyllabusMatch {
  readonly matchedTopicIds: readonly string[];
  /** Share (0..1) of pasted syllabus items matched to at least one topic of the bank. */
  readonly coverage: number;
  readonly matchedItems: readonly string[];
  readonly unmatchedItems: readonly string[];
}

const STOPWORDS = new Set(["para", "como", "pelo", "pela", "entre", "sobre", "suas", "seus", "dentre", "assim"]);
const STEM = 5;
const THRESHOLD = 0.6;

const PT_STOPWORDS = new Set([
  "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "da", "do", "das", "dos",
  "em", "na", "no", "nas", "nos", "por", "pela", "pelo", "pelas", "pelos", "para",
  "com", "sem", "sob", "sobre", "entre", "ate", "apos", "ante", "contra", "desde",
  "e", "ou", "mas", "que", "se", "ao", "aos", "como", "mais", "menos", "muito",
  "seu", "sua", "seus", "suas", "esse", "essa", "este", "esta", "isso", "isto",
  "ser", "estar", "ter", "haver", "fazer", "pode", "podem", "nao", "sim", "tambem",
  "quando", "onde", "qual", "quais", "cujo", "cuja", "todo", "toda", "todos", "todas",
  "outro", "outra", "outros", "outras", "mesmo", "mesma", "cada", "inclusive",
  "relacao", "relativos", "relativas", "dispoe", "institui", "define", "aprova",
  "considerando", "respectivas", "respectivos", "meio", "atraves", "partir", "uso",
  "dentre", "assim", "bem", "tais",
]);

const ENGLISH_STOPWORDS = new Set([
  "the", "and", "that", "with", "which", "from", "this", "for", "are", "have",
  "not", "their", "they", "was", "were", "been", "about", "into", "according",
]);

/** Unambiguous technical brands and acronyms (uppercase acronyms matched case-sensitively). */
const TECHNICAL_BRANDS_RE =
  /\b(OAuth|OpenID|OIDC|JWT|JSON|XML|YAML|HTML|CSS|JavaScript|TypeScript|Node\.js|React|Angular|Vue|Python|Java|Kotlin|Golang|Rust|Docker|Kubernetes|K8s|Terraform|Ansible|Jenkins|GitLab|GitHub|GitOps|Scrum|Kanban|DevOps|DevSecOps|FinOps|MLOps|SRE|CI\/CD|TDD|BDD|DDD|SOLID|DRY|KISS|YAGNI|UML|BPMN|SOA|REST|RESTful|GraphQL|gRPC|SOAP|WSDL|UDDI|MQTT|AMQP|Kafka|RabbitMQ|SQL|NoSQL|PostgreSQL|MySQL|Oracle|MongoDB|Redis|Elasticsearch|ACID|OLAP|OLTP|ETL|ELT|TCP|UDP|ICMP|IPv4|IPv6|CIDR|DNS|DHCP|HTTP|HTTPS|FTP|SSH|TLS|SSL|SNMP|BGP|OSPF|VLAN|MPLS|SDN|NAT|VPN|OWASP|SIEM|SOAR|EDR|XDR|IDS|IPS|WAF|PKI|RBAC|ABAC|LDAP|SAML|Kerberos|RADIUS|DDoS|XSS|CSRF|SSRF|SQLi|APT|CVE|CVSS|Linux|Windows|POSIX|AWS|Azure|GCP|IaaS|PaaS|SaaS|Serverless|COBIT|ITIL|PMBOK|TOGAF|CMMI|ISO\/IEC|NIST|LGPD|PDTI|PETI|CETI|PNRS|CNJ|TCE|LLM|RAG|NLP|PyTorch|TensorFlow|Pandas|NumPy|SHAP|LIME|LangChain|MCP)\b/g;

/** Unambiguous single-word technical, grammatical, mathematical, or legal terms. */
const SINGLE_WORD_DOMAIN_TERMS = new Set([
  "refatoracao", "criptografia", "assimetrica", "simetrica", "microsservico",
  "encapsulamento", "polimorfismo", "heranca", "normalizacao", "desnormalizacao",
  "anonimizacao", "pseudonimizacao", "virtualizacao", "conteinerizacao", "orquestracao",
  "observabilidade", "telemetria", "idempotencia", "ransomware", "phishing", "malware",
  "spyware", "rootkit", "firewall", "antivirus", "esteganografia", "biometria",
  "roteamento", "comutacao", "subrede", "hipervisor", "escalonamento", "deadlock",
  "paginacao", "probabilidade", "combinatoria", "permutacao", "arranjo", "logaritmo",
  "trigonometria", "geometria", "porcentagem", "juros", "tautologia", "contradicao",
  "contingencia", "silogismo", "crase", "ortografia", "acentuacao", "pontuacao",
  "concordancia", "regencia", "morfologia", "sintaxe", "semantica", "pronominal",
  "proclise", "enclise", "mesoclise", "hifenizacao", "coerencia", "intertextualidade",
  "improbidade", "licitacao", "pregao", "inexigibilidade", "dispensa", "peculato",
  "prevaricacao", "concussao", "corrupcao", "sindicancia", "aposentadoria",
  "estabilidade", "vitaliciedade", "remuneracao", "subsidio", "jurisprudencia", "sumula",
]);

export const normalizeText = (s: string): string =>
  s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

const stems = (normalized: string): string[] =>
  normalized.split(" ").filter((t) => t.length >= 4 && !STOPWORDS.has(t)).map((t) => t.slice(0, STEM));

const lightSingular = (w: string): string => {
  if (w.length >= 6 && w.endsWith("oes")) return `${w.slice(0, -3)}ao`;
  if (w.length >= 6 && w.endsWith("ais")) return `${w.slice(0, -3)}al`;
  if (w.length >= 6 && w.endsWith("eis")) return `${w.slice(0, -3)}el`;
  if (w.length >= 5 && w.endsWith("s") && !/(?:ss|us|is|os)$/.test(w)) return w.slice(0, -1);
  return w;
};

const contentTokens = (text: string): string[] =>
  normalizeText(text)
    .split(" ")
    .filter((w) => w.length >= 3 && !PT_STOPWORDS.has(w) && !/^\d+$/.test(w))
    .map(lightSingular);

interface AtomicPhrase {
  readonly norm: string;
  readonly tokens: readonly string[];
  readonly brands: readonly string[];
}

const escapeRe = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

const extractAtomicPhrases = (rawTitle: string): AtomicPhrase[] => {
  const expanded = rawTitle.replace(/\(([^)]*)\)/g, " , $1 , ");
  const parts = expanded.split(/[,;:•\n]+/);
  const phrases: AtomicPhrase[] = [];
  for (const rawPart of parts) {
    const cleaned = rawPart.replace(/^[\s.\-–—]+|[\s.\-–—]+$/g, "");
    if (cleaned.length < 3) continue;
    const tokens = contentTokens(cleaned);
    const brands = [...new Set([...cleaned.matchAll(TECHNICAL_BRANDS_RE)].map((m) => m[1]!))];
    if (tokens.length === 0 && brands.length === 0) continue;
    phrases.push({ norm: normalizeText(cleaned), tokens, brands });
  }
  return phrases;
};

const isEnglishText = (rawText: string): boolean => {
  const words = normalizeText(rawText).split(" ");
  let hits = 0;
  for (const w of words) {
    if (ENGLISH_STOPWORDS.has(w)) {
      hits += 1;
      if (hits >= 3) return true;
    }
  }
  return false;
};

/** Application service: lexical, accent/case-insensitive matching of pasted syllabuses and exam questions. */
export class SyllabusTextMatcherService {
  match(
    rawText: string,
    tree: readonly SyllabusNode[],
    availableTopicIds?: ReadonlySet<string>
  ): SyllabusMatch {
    const nodes = tree.flatMap((root) => this.flatten(root)).filter(
      (n) => !availableTopicIds || n.collectIds().some((id) => availableTopicIds.has(id))
    );
    const items = rawText
      .split(/[\n;•]+/)
      .map((i) => i.replace(/^\s*[\d]+[.)\-]*\s*/, "").trim())
      .filter((i) => stems(normalizeText(i)).length > 0);

    const matchedIds = new Set<string>();
    const matchedItems: string[] = [];
    const unmatchedItems: string[] = [];
    for (const item of items) {
      const norm = normalizeText(item);
      const itemStems = new Set(stems(norm));
      let hit = false;
      for (const node of nodes) {
        if (this.nodeMatches(node, norm, itemStems)) {
          matchedIds.add(node.id);
          hit = true;
        }
      }
      (hit ? matchedItems : unmatchedItems).push(item);
    }
    return {
      matchedTopicIds: [...matchedIds],
      coverage: items.length === 0 ? 0 : matchedItems.length / items.length,
      matchedItems,
      unmatchedItems,
    };
  }

  /**
   * High-precision phrase-first + case-sensitive-acronym matcher for classifying an exam question
   * against a syllabus tree, with exclusive best-axis filtering to prevent cross-domain noise.
   */
  matchQuestion(questionText: string, tree: readonly SyllabusNode[]): readonly string[] {
    const qNorm = normalizeText(questionText);
    if (!qNorm) return [];
    const qTokens = new Set(contentTokens(questionText));
    if (qTokens.size === 0) return [];
    const qLower = questionText.toLowerCase();
    const qIsEnglish = isEnglishText(questionText);

    const rootResults: Array<{ score: number; matchedIds: string[] }> = [];

    for (const root of tree) {
      const isEnglishAxis = /lingua\s+inglesa|ingles/i.test(normalizeText(root.title));
      if (isEnglishAxis && !qIsEnglish) continue;

      let bestRootScore = 0;
      const rootMatched: string[] = [];

      const visit = (node: SyllabusNode) => {
        const sc = this.scoreNode(node, questionText, qLower, qNorm, qTokens);
        if (sc >= 3.5) {
          rootMatched.push(node.id);
          if (sc > bestRootScore) bestRootScore = sc;
        }
        for (const child of node.children) visit(child);
      };
      visit(root);

      if (bestRootScore >= 3.5) {
        rootResults.push({ score: bestRootScore, matchedIds: rootMatched });
      }
    }

    if (rootResults.length === 0) return [];
    const topScore = Math.max(...rootResults.map((r) => r.score));
    const winners = new Set<string>();
    for (const r of rootResults) {
      if (r.score >= topScore * 0.8) {
        for (const id of r.matchedIds) winners.add(id);
      }
    }
    return [...winners];
  }

  private scoreNode(
    node: SyllabusNode,
    qRaw: string,
    qLower: string,
    qNorm: string,
    qTokens: ReadonlySet<string>
  ): number {
    const phrases = extractAtomicPhrases(node.title);
    let best = 0;

    for (const p of phrases) {
      // 1. Exact technical brand / case-sensitive uppercase acronym (with Unicode word boundaries)
      for (const brand of p.brands) {
        const isUpperAcronym = brand === brand.toUpperCase() && /[A-Z]/.test(brand);
        const re = new RegExp(
          `(?<![A-Za-zÀ-ÿ0-9])${escapeRe(isUpperAcronym ? brand : brand.toLowerCase())}(?![A-Za-zÀ-ÿ0-9])`
        );
        if (re.test(isUpperAcronym ? qRaw : qLower)) {
          best = Math.max(best, 4.5);
        }
      }

      if (p.tokens.length === 0) continue;

      // 2. Single-word phrase: strictly limited to unambiguous domain terms
      if (p.tokens.length === 1) {
        const w = p.tokens[0]!;
        if (SINGLE_WORD_DOMAIN_TERMS.has(w) && qTokens.has(w)) {
          best = Math.max(best, 3.5);
        }
        continue;
      }

      // 3. Exact contiguous multi-word phrase match (>= 8 chars)
      if (p.norm.length >= 8 && ` ${qNorm} `.includes(` ${p.norm} `)) {
        best = Math.max(best, 5.0 + 0.5 * Math.min(p.tokens.length, 4));
        continue;
      }

      // 4. 3+ word co-occurrence (2-word phrases MUST match contiguously above to avoid scattered false hits)
      if (p.tokens.length >= 3) {
        const hits = p.tokens.filter((w) => qTokens.has(w)).length;
        if (hits >= 3 && hits / p.tokens.length >= 0.75) {
          best = Math.max(best, 4.0 + 0.3 * hits);
        }
      }
    }

    return best;
  }

  private flatten(node: SyllabusNode): SyllabusNode[] {
    return [node, ...node.children.flatMap((c) => this.flatten(c))];
  }

  private nodeMatches(node: SyllabusNode, normalizedItem: string, itemStems: ReadonlySet<string>): boolean {
    const title = normalizeText(node.title);
    if (title.length > 0 && ` ${normalizedItem} `.includes(` ${title} `)) return true;
    const titleStems = stems(title);
    if (titleStems.length === 0) return false;
    const hits = titleStems.filter((s) => itemStems.has(s)).length;
    return hits / titleStems.length >= THRESHOLD;
  }
}
