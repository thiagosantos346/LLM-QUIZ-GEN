# SPDX-License-Identifier: AGPL-3.0-only
"""Web HTML exam page extractor using httpx + BeautifulSoup4."""

from __future__ import annotations

import httpx
from bs4 import BeautifulSoup

from src.domain import IWebParserPort
from src.infrastructure.security.url_safety import safe_http_get


class BeautifulSoupWebParser(IWebParserPort):
    """Fetches a web page and extracts clean question text without navigation chrome."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        resolve_dns: bool = True,
    ) -> None:
        self._client = client
        self._resolve_dns = resolve_dns

    def extract_text_from_url(self, url: str) -> str:
        if self._client is not None:
            resp = safe_http_get(
                self._client,
                url,
                timeout=15.0,
                resolve_dns=self._resolve_dns,
            )
            resp.raise_for_status()
            html = resp.text
        else:
            with httpx.Client(follow_redirects=False, timeout=15.0) as client:
                resp = safe_http_get(
                    client,
                    url,
                    timeout=15.0,
                    resolve_dns=self._resolve_dns,
                )
                resp.raise_for_status()
                html = resp.text
        return self.extract_text_from_html(html)

    def extract_text_from_html(self, html: str) -> str:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
            tag.decompose()
        lines = [line.strip() for line in soup.get_text("\n").splitlines()]
        return "\n".join(line for line in lines if line)
