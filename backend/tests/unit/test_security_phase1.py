# SPDX-License-Identifier: AGPL-3.0-only
"""Phase 1 security & reliability regression tests (SSRF, upload caps, SQLite close, headers)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from src.infrastructure.parsers.web_parser import BeautifulSoupWebParser
from src.infrastructure.persistence.sqlite_repositories import open_sqlite_session
from src.infrastructure.security.url_safety import safe_http_get, validate_public_http_url
from src.presentation.dependencies import build_container
from src.presentation.main import create_app


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/prova.pdf",
        "http://localhost:11434/api/tags",
        "http://127.0.0.1:8000/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
        "http://192.168.1.1/router",
        "http://[::1]:8000/api/v1/questions",
        "http://metadata.google.internal/computeMetadata/v1/",
    ],
)
def test_validate_public_http_url_blocks_ssrf_targets(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_public_http_url(bad_url, resolve_dns=False)


def test_safe_http_get_blocks_redirect_to_loopback() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "93.184.216.34":
            return httpx.Response(302, headers={"Location": "http://127.0.0.1:11434/api/tags"})
        return httpx.Response(200, text="SHOULD NOT REACH")

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    try:
        with pytest.raises(ValueError, match="anti-SSRF"):
            safe_http_get(client, "https://93.184.216.34/exam", resolve_dns=False)
    finally:
        client.close()


def test_web_parser_allows_public_ip_html_extraction() -> None:
    def _handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body><p>Questao 1</p></body></html>")

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    try:
        parser = BeautifulSoupWebParser(client=client, resolve_dns=False)
        assert parser.extract_text_from_url("https://93.184.216.34/prova") == "Questao 1"
    finally:
        client.close()


def test_open_sqlite_session_explicitly_closes_connection(tmp_path: Path) -> None:
    db_path = tmp_path / "close_test.db"
    captured: list[sqlite3.Connection] = []
    with open_sqlite_session(db_path) as conn:
        captured.append(conn)
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO t (id) VALUES (1)")

    with pytest.raises(sqlite3.ProgrammingError):
        captured[0].execute("SELECT 1")


def test_security_headers_and_upload_validation_on_api(tmp_path: Path) -> None:
    container = build_container(
        db_path=tmp_path / "test.db",
        assets_dir=tmp_path / "assets",
        chroma_dir=tmp_path / "chroma",
        documents_dir=tmp_path / "docs",
    )
    app = create_app(container)
    client = TestClient(app)

    # Security headers present on /health
    health = client.get("/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert health.headers["Referrer-Policy"] == "no-referrer"

    # SSRF blocked cleanly with HTTP 400 on /api/v1/extractions/url
    ssrf_resp = client.post(
        "/api/v1/extractions/url",
        json={"url": "http://127.0.0.1:11434/api/tags", "board": "FGV"},
    )
    assert ssrf_resp.status_code == 400
    assert "anti-SSRF" in ssrf_resp.json()["detail"]

    # Non-PDF disguised file rejected with HTTP 400 on /api/v1/documents/upload
    bad_upload = client.post(
        "/api/v1/documents/upload",
        files=[("files", ("fake.pdf", b"<html>not a pdf</html>", "application/pdf"))],
    )
    assert bad_upload.status_code == 400
    assert "%PDF-" in bad_upload.json()["detail"]
