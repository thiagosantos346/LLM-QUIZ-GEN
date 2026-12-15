# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP JSON-RPC / SSE adapter for the PCI Concursos MCP server."""

from __future__ import annotations

import json
import logging
import re
from typing import Any
from urllib.parse import urljoin

import httpx

from src.domain.ports import (
    DiscoveredExam,
    DownloadedExamFile,
    ExamDownloadResult,
    IExamDiscoveryMcpPort,
)

logger = logging.getLogger(__name__)

DEFAULT_PCI_MCP_ENDPOINT = "https://mcp.pciconcursos.com.br/mcp"
_DEFAULT_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LLM-Quiz-Gen/1.0",
}
_DATA_ATTR_RE = re.compile(
    r'data-code="([^"]+)"\s+data-arquivo="([^"]+)"',
    re.IGNORECASE,
)
_DATA_ARQUIVO_RE = re.compile(
    r'data-arquivo="([^"]+\.pdf)"',
    re.IGNORECASE,
)
_DIRECT_PDF_HREF_RE = re.compile(
    r'href="([^"]+\.pdf(?:\?[^"]*)?)"',
    re.IGNORECASE,
)
_ANTIBOT_MARKERS = (
    "cf-turnstile",
    "challenges.cloudflare.com",
    "provascaptchaok",
    "just a moment",
    "verifique que você é humano",
    "g-recaptcha",
    "hcaptcha",
)


def _slug_from_url(url: str, fallback: str) -> str:
    cleaned = url.rstrip("/")
    if cleaned and "/" in cleaned:
        last = cleaned.split("/")[-1].strip()
        if last:
            return last
    slug = re.sub(r"[^a-z0-9]+", "-", fallback.lower()).strip("-")
    return slug[:80] or "prova"


def _safe_pdf_filename(slug: str, raw_name: str) -> str:
    clean_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", raw_name).strip("_")
    if not clean_name.lower().endswith(".pdf"):
        clean_name += ".pdf"
    slug_part = slug[:65].strip("-") or "prova"
    if len(clean_name) > 65:
        clean_name = f"{clean_name[:52]}_{clean_name[-12:]}"
    return f"{slug_part}___{clean_name}"


def _looks_like_antibot(text: str) -> bool:
    low = text.lower()
    return any(marker in low for marker in _ANTIBOT_MARKERS)


def _extract_listed_filenames(html: str) -> list[str]:
    names: list[str] = []
    for match in _DATA_ARQUIVO_RE.finditer(html):
        fname = match.group(1).strip()
        if fname and fname not in names and "discursiva" not in fname.lower():
            names.append(fname)
    return names


class PciConcursosMcpClient(IExamDiscoveryMcpPort):
    """Calls `pesquisar_provas` on the PCI Concursos MCP server over HTTP/SSE."""

    def __init__(
        self,
        endpoint: str = DEFAULT_PCI_MCP_ENDPOINT,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._endpoint = endpoint
        self._timeout = timeout_seconds
        self._req_id = 0
        self._query_cache: dict[str, list[DiscoveredExam]] = {}

    def search_exams(self, query: str) -> list[DiscoveredExam]:
        normalized = re.sub(r"\s+", " ", query).strip()
        if not normalized:
            return []
        if normalized in self._query_cache:
            return list(self._query_cache[normalized])

        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": "tools/call",
            "params": {
                "name": "pesquisar_provas",
                "arguments": {"termo": normalized},
            },
        }
        try:
            with httpx.Client(timeout=self._timeout, follow_redirects=True) as client:
                resp = client.post(self._endpoint, json=payload, headers=_DEFAULT_HEADERS)
                resp.raise_for_status()
                raw_json = self._parse_mcp_response(resp)
        except Exception as exc:
            logger.warning("PCI MCP search failed for '%s': %s", normalized, exc)
            self._query_cache[normalized] = []
            return []

        exams = self._extract_exams_from_rpc(raw_json)
        self._query_cache[normalized] = exams
        return list(exams)

    def download_exam_pdfs(self, exam: DiscoveredExam) -> ExamDownloadResult:
        """Fetch exam & answer-key PDFs via standard HTTP GET without bypassing anti-bot gates."""
        if not exam.page_url:
            return ExamDownloadResult(
                files=(),
                blocked_by_antibot=False,
                detail="URL da prova ausente.",
            )

        headers = {
            "User-Agent": _DEFAULT_HEADERS["User-Agent"],
            "Accept": "text/html,application/pdf,*/*;q=0.8",
        }
        try:
            with httpx.Client(
                timeout=self._timeout, follow_redirects=True, headers=headers
            ) as client:
                page_resp = client.get(exam.page_url)
                if page_resp.status_code in (403, 429, 503) or _looks_like_antibot(page_resp.text):
                    listed = _extract_listed_filenames(page_resp.text)
                    files_hint = (
                        f" Arquivos disponíveis na página: {', '.join(listed)}."
                        if listed
                        else ""
                    )
                    return ExamDownloadResult(
                        files=(),
                        blocked_by_antibot=True,
                        detail=(
                            "O site da PCI Concursos exige verificação humana (Cloudflare "
                            "Turnstile) antes de liberar o download dos PDFs."
                            f"{files_hint} Clique em 'Abrir na PCI', baixe os arquivos no "
                            "navegador e envie-os ao Cofre."
                        ),
                    )
                page_resp.raise_for_status()
                pdf_urls = self._discover_pdf_urls(exam, page_resp.text)
                if not pdf_urls:
                    return ExamDownloadResult(
                        files=(),
                        blocked_by_antibot=False,
                        detail=(
                            "Nenhum link direto de PDF encontrado nesta página. "
                            "Abra o link no navegador para baixar manualmente."
                        ),
                    )

                downloaded: list[DownloadedExamFile] = []
                blocked = False
                for pdf_url in pdf_urls:
                    raw_name = pdf_url.split("?", 1)[0].rstrip("/").split("/")[-1]
                    if "discursiva" in raw_name.lower() or "edital" in raw_name.lower():
                        continue
                    r_pdf = client.get(pdf_url)
                    if r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF"):
                        downloaded.append(
                            DownloadedExamFile(
                                filename=_safe_pdf_filename(exam.slug, raw_name),
                                content=r_pdf.content,
                                url=pdf_url,
                            )
                        )
                    else:
                        if r_pdf.status_code in (403, 429, 503) or _looks_like_antibot(r_pdf.text):
                            blocked = True
                            break

                if downloaded:
                    return ExamDownloadResult(
                        files=tuple(downloaded),
                        blocked_by_antibot=False,
                        detail=f"{len(downloaded)} PDF(s) baixado(s) com sucesso.",
                    )
                if blocked:
                    return ExamDownloadResult(
                        files=(),
                        blocked_by_antibot=True,
                        detail=(
                            "O download automático exigiu verificação humana (Turnstile). "
                            "Abra o link no navegador, baixe os PDFs e envie-os ao Cofre."
                        ),
                    )
                return ExamDownloadResult(
                    files=(),
                    blocked_by_antibot=False,
                    detail="Os links da página não retornaram arquivos PDF diretamente.",
                )
        except Exception as exc:
            logger.warning("Failed to download exam PDFs from %s: %s", exam.page_url, exc)
            return ExamDownloadResult(
                files=(),
                blocked_by_antibot=False,
                detail=f"Falha ao acessar a página da prova: {exc}",
            )

    @staticmethod
    def _parse_mcp_response(resp: httpx.Response) -> dict[str, Any] | None:
        ctype = resp.headers.get("Content-Type", "").lower()
        if "text/event-stream" in ctype:
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    payload = line[len("data:") :].strip()
                    if payload:
                        parsed = json.loads(payload)
                        if isinstance(parsed, dict):
                            return parsed
            return None
        parsed = resp.json()
        return parsed if isinstance(parsed, dict) else None

    @staticmethod
    def _extract_exams_from_rpc(raw_json: dict[str, Any] | None) -> list[DiscoveredExam]:
        if not raw_json:
            return []
        content_list = raw_json.get("result", {}).get("content", [])
        if not isinstance(content_list, list) or not content_list:
            return []
        first = content_list[0]
        inner_text = first.get("text", "{}") if isinstance(first, dict) else "{}"
        try:
            parsed = json.loads(inner_text)
        except json.JSONDecodeError:
            return []
        rows = parsed.get("data", []) if isinstance(parsed, dict) else []
        if not isinstance(rows, list):
            return []

        results: list[DiscoveredExam] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            link = str(row.get("link") or "").strip()
            if not link:
                continue
            ext_id = str(row.get("id") or "").strip()
            title = str(row.get("descricao") or "Prova de Concurso").strip()
            org = str(row.get("orgao") or "").strip()
            board = str(row.get("organizadora") or "").strip()
            raw_year = row.get("ano")
            year: int | None = None
            if isinstance(raw_year, int):
                year = raw_year
            elif isinstance(raw_year, str) and raw_year.isdigit():
                year = int(raw_year)
            slug = _slug_from_url(link, f"{title}-{org}-{board}-{year or ''}")
            results.append(
                DiscoveredExam(
                    external_id=ext_id or slug,
                    title=title,
                    organization=org,
                    year=year,
                    board=board,
                    page_url=link,
                    slug=slug,
                )
            )
        return results

    @staticmethod
    def _discover_pdf_urls(exam: DiscoveredExam, html: str) -> list[str]:
        urls: list[str] = []
        if exam.external_id.isdigit():
            for match in _DATA_ATTR_RE.finditer(html):
                code, fname = match.group(1), match.group(2)
                candidate = f"https://www.pciconcursos.com.br/provas/{exam.external_id}/{code}/{fname}"
                if candidate not in urls:
                    urls.append(candidate)
        for match in _DIRECT_PDF_HREF_RE.finditer(html):
            candidate = urljoin(exam.page_url, match.group(1))
            if candidate not in urls:
                urls.append(candidate)
        return urls
