# SPDX-License-Identifier: AGPL-3.0-only
"""Authoritative web research service for grounding generated questions in official docs."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

from src.infrastructure.security.url_safety import safe_http_get

logger = logging.getLogger(__name__)

_DDG_HTML_URL = "https://html.duckduckgo.com/html/"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# Authoritative/official documentation & legal domains prioritized for technical grounding
OFFICIAL_DOMAIN_TIERS: tuple[str, ...] = (
    # AI / Agentic / Software Engineering official docs
    "docs.anthropic.com",
    "anthropic.com",
    "modelcontextprotocol.io",
    "docs.github.com",
    "github.blog",
    "platform.openai.com",
    "openai.com",
    "ai.google.dev",
    "cloud.google.com",
    "learn.microsoft.com",
    "docs.aws.amazon.com",
    "aws.amazon.com",
    "developer.mozilla.org",
    "martinfowler.com",
    # Security / Standards / Infra / Data
    "owasp.org",
    "nist.gov",
    "csrc.nist.gov",
    "iso.org",
    "ietf.org",
    "rfc-editor.org",
    "kubernetes.io",
    "postgresql.org",
    "docs.python.org",
    "scikit-learn.org",
    "pytorch.org",
    "tensorflow.org",
    "langchain.com",
    "python.langchain.com",
    # Brazilian Law & Public Control official portals
    "planalto.gov.br",
    "portal.tcu.gov.br",
    "tcu.gov.br",
    "tce.go.gov.br",
    "gov.br",
    "stf.jus.br",
    "stj.jus.br",
    "cnj.jus.br",
    "senado.leg.br",
    "camara.leg.br",
)

# Curated official documentation endpoints for high-value emerging & technical topics
_CURATED_OFFICIAL_URLS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (
        ("agentiv", "agente", "assistida por intelig", "claude", "coding agent", "llm", "mcp"),
        "Anthropic — Building Effective Agents (Documentação Oficial)",
        "https://www.anthropic.com/engineering/building-effective-agents",
    ),
    (
        (
            "agentiv",
            "agente",
            "assistida por intelig",
            "copilot",
            "código",
            "codigo",
            "engenharia de software",
        ),
        "GitHub Docs — About GitHub Copilot & Coding Agent (Documentação Oficial)",
        "https://docs.github.com/en/copilot/about-github-copilot/what-is-github-copilot",
    ),
    (
        ("mcp", "model context protocol", "agentiv", "ferramenta", "tool use", "claude"),
        "Model Context Protocol (MCP) — Specification & Architecture (Oficial)",
        "https://modelcontextprotocol.io/introduction",
    ),
    (
        (
            "prompt",
            "claude",
            "llm",
            "generativ",
            "rag",
            "inteligência artificial",
            "inteligencia artificial",
        ),
        "Anthropic Docs — Prompt Engineering Overview (Documentação Oficial)",
        "https://docs.anthropic.com/en/docs/build-with-claude/prompt-engineering/overview",
    ),
    (
        ("owasp", "segurança", "seguranca", "vulnerab", "llm", "injeção", "injecao"),
        "OWASP — Top 10 for Large Language Model Applications (Oficial)",
        "https://owasp.org/www-project-top-10-for-large-language-model-applications/",
    ),
    (
        ("kubernetes", "k8s", "container", "orquestração", "orquestracao", "cloud"),
        "Kubernetes Official Documentation — Concepts",
        "https://kubernetes.io/docs/concepts/overview/",
    ),
    (
        (
            "postgresql",
            "postgres",
            "sql",
            "isolamento",
            "acid",
            "transaç",
            "transac",
            "banco de dados",
        ),
        "PostgreSQL Official Docs — Transaction Isolation",
        "https://www.postgresql.org/docs/current/transaction-iso.html",
    ),
    (
        (
            "scikit",
            "machine learning",
            "aprendizado de máquina",
            "ciência de dados",
            "ciencia de dados",
        ),
        "scikit-learn Official Documentation — Supervised Learning",
        "https://scikit-learn.org/stable/supervised_learning.html",
    ),
    (
        ("devops", "ci/cd", "entrega contínua", "integração contínua", "microsservi"),
        "Martin Fowler — Continuous Integration & Software Architecture",
        "https://martinfowler.com/articles/continuousIntegration.html",
    ),
)
# Low-quality or exam-scraper domains excluded from theoretical grounding
_EXCLUDED_DOMAINS: tuple[str, ...] = (
    "qconcursos.com",
    "tecconcursos.com.br",
    "pciconcursos.com.br",
    "estrategiaconcursos.com.br",
    "grancursosonline.com.br",
    "brainly.com.br",
    "passeidireto.com",
    "youtube.com",
    "pinterest.com",
    "facebook.com",
    "instagram.com",
    "tiktok.com",
)


@dataclass(frozen=True)
class OfficialWebSource:
    title: str
    url: str
    domain: str
    excerpt: str
    is_official: bool

    def to_chunk(self) -> str:
        badge = "FONTE OFICIAL" if self.is_official else "REFERÊNCIA TÉCNICA"
        return f"[{badge} · {self.domain}] {self.title}\nURL: {self.url}\n{self.excerpt}"

    def to_dict(self) -> dict[str, str | bool]:
        return {
            "title": self.title,
            "url": self.url,
            "domain": self.domain,
            "excerpt": self.excerpt[:400],
            "is_official": self.is_official,
        }


def _extract_domain(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _is_official_domain(domain: str) -> bool:
    return any(
        domain == official or domain.endswith(f".{official}") for official in OFFICIAL_DOMAIN_TIERS
    )


def _is_excluded_domain(domain: str) -> bool:
    return any(domain == bad or domain.endswith(f".{bad}") for bad in _EXCLUDED_DOMAINS)


def _unwrap_ddg_url(href: str) -> str:
    if "duckduckgo.com/l/?" in href:
        parsed = urlparse(href)
        qs = parse_qs(parsed.query)
        target = qs.get("uddg", [""])[0]
        if target:
            return unquote(target)
    return href


def _extract_clean_page_text(html: str, max_chars: int = 1800) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "noscript", "form"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    if not isinstance(main, Tag):
        return ""
    paragraphs: list[str] = []
    for el in main.find_all(["h1", "h2", "h3", "p", "li", "pre"]):
        txt = " ".join(el.get_text(" ", strip=True).split())
        if len(txt) >= 35:
            paragraphs.append(txt)
        if sum(len(p) for p in paragraphs) >= max_chars + 400:
            break
    joined = "\n".join(paragraphs)
    return joined[:max_chars].strip()


class OfficialWebResearchService:
    """Searches official/authoritative web documentation to ground questions on emerging topics."""

    def __init__(self, timeout_seconds: float = 10.0) -> None:
        self._timeout = timeout_seconds

    def research_topic(
        self,
        *,
        topic: str,
        discipline: str | None = None,
        max_sources: int = 3,
    ) -> list[OfficialWebSource]:
        """Search web for authoritative docs on `topic`, prioritizing official domains."""
        clean_topic = re.sub(r"\s+", " ", topic).strip()
        if not clean_topic:
            return []

        queries = self._build_authoritative_queries(clean_topic, discipline)
        candidates: list[tuple[int, str, str, str]] = []  # (priority, title, url, snippet)
        seen_urls: set[str] = set()

        # Tier 1: Direct curated official documentation matching the topic keywords
        low_topic = f"{clean_topic} {discipline or ''}".lower()
        for keywords, title, url in _CURATED_OFFICIAL_URLS:
            score = sum(1 for kw in keywords if kw in low_topic)
            if score > 0 and url not in seen_urls:
                seen_urls.add(url)
                candidates.append((3 + score, title, url, ""))

        with httpx.Client(
            timeout=self._timeout,
            follow_redirects=False,
            headers={"User-Agent": _USER_AGENT},
        ) as client:
            if len(candidates) < max_sources:
                for q in queries:
                    for title, url, snippet in self._search_ddg(client, q):
                        if url in seen_urls:
                            continue
                        domain = _extract_domain(url)
                        if not domain or _is_excluded_domain(domain):
                            continue
                        seen_urls.add(url)
                        prio = 2 if _is_official_domain(domain) else 1
                        candidates.append((prio, title, url, snippet))
                    if len(candidates) >= max_sources * 2:
                        break

            # Sort curated & official domains first
            candidates.sort(key=lambda item: item[0], reverse=True)
            results: list[OfficialWebSource] = []

            for prio, title, url, snippet in candidates[: max_sources * 2]:
                if len(results) >= max_sources:
                    break
                domain = _extract_domain(url)
                excerpt = self._fetch_excerpt(client, url) or snippet
                if len(excerpt) < 60:
                    continue
                results.append(
                    OfficialWebSource(
                        title=title,
                        url=url,
                        domain=domain,
                        excerpt=excerpt,
                        is_official=(prio >= 2),
                    )
                )

        return results

    @staticmethod
    def _build_authoritative_queries(topic: str, discipline: str | None) -> list[str]:
        low = f"{topic} {discipline or ''}".lower()
        queries: list[str] = []

        # Emerging AI-assisted SE / Agentic topics -> target Anthropic, GitHub Copilot, MCP, OpenAI
        if any(
            kw in low
            for kw in (
                "agentiv",
                "agente",
                "assistida por intelig",
                "copilot",
                "claude",
                "llm",
                "prompt",
                "mcp",
                "rag",
            )
        ):
            queries.append(
                f"{topic[:90]} site:docs.anthropic.com OR site:docs.github.com "
                "OR site:modelcontextprotocol.io OR site:learn.microsoft.com"
            )
            queries.append(
                f"agentic software engineering coding agents {topic[:60]} "
                "official documentation anthropic github copilot"
            )
        elif any(kw in low for kw in ("lei ", "constitui", "decreto", "resolu", "regimento")):
            queries.append(
                f"{topic[:90]} site:planalto.gov.br OR site:tcu.gov.br OR site:tce.go.gov.br"
            )
        else:
            queries.append(f"{topic[:90]} documentação oficial OR specification OR documentation")

        # Clean general authoritative fallback
        queries.append(f"{topic[:100]} {discipline or ''}".strip())
        return list(dict.fromkeys(queries))[:3]

    def _search_ddg(self, client: httpx.Client, query: str) -> list[tuple[str, str, str]]:
        try:
            resp = client.post(_DDG_HTML_URL, data={"q": query})
            if resp.status_code != 200:
                return []
            soup = BeautifulSoup(resp.text, "html.parser")
            hits: list[tuple[str, str, str]] = []
            for res in soup.select(".result"):
                a_tag = res.select_one("a.result__a")
                snip_tag = res.select_one(".result__snippet")
                if not a_tag:
                    continue
                href = str(a_tag.get("href") or "").strip()
                url = _unwrap_ddg_url(href)
                if not url.startswith(("http://", "https://")):
                    continue
                title = " ".join(a_tag.get_text(" ", strip=True).split())
                snippet = " ".join(snip_tag.get_text(" ", strip=True).split()) if snip_tag else ""
                hits.append((title, url, snippet))
            return hits[:10]
        except Exception as exc:
            logger.warning("DuckDuckGo search failed for '%s': %s", query, exc)
            return []

    def _fetch_excerpt(self, client: httpx.Client, url: str) -> str:
        try:
            resp = safe_http_get(client, url, timeout=self._timeout)
            if resp.status_code != 200:
                return ""
            ctype = resp.headers.get("Content-Type", "").lower()
            if "html" not in ctype and "text" not in ctype:
                return ""
            return _extract_clean_page_text(resp.text, max_chars=1600)
        except Exception:
            return ""
