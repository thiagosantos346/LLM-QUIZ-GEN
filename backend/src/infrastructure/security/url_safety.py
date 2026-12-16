# SPDX-License-Identifier: AGPL-3.0-only
"""Outbound HTTP URL validation and SSRF-safe redirect handling."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
    }
)
_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".home.arpa")


def _is_forbidden_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_http_url(url: str, *, resolve_dns: bool = True) -> str:
    """Validates that a URL uses http(s) and points exclusively to public routable IPs."""
    candidate = (url or "").strip()
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(
            f"Esquema de URL não permitido: '{parsed.scheme or 'vazio'}'. Use http ou https."
        )
    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        raise ValueError("URL inválida: hostname ausente.")
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(_BLOCKED_SUFFIXES):
        raise ValueError(f"Host bloqueado por política anti-SSRF: '{hostname}'.")

    # Direct IP literal check
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        if _is_forbidden_ip(hostname):
            raise ValueError(
                f"Endereço IP privado/interno bloqueado por política anti-SSRF: '{hostname}'."
            )
        return candidate

    if resolve_dns:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(hostname, port)
        except socket.gaierror as exc:
            raise ValueError(f"Não foi possível resolver o host '{hostname}'.") from exc
        resolved_ips = {str(info[4][0]) for info in infos if info[4]}
        if not resolved_ips:
            raise ValueError(f"Host '{hostname}' não retornou endereços IP válidos.")
        for ip_str in resolved_ips:
            if _is_forbidden_ip(ip_str):
                raise ValueError(
                    f"Host '{hostname}' resolve para IP interno/privado bloqueado "
                    "por política anti-SSRF."
                )

    return candidate


def safe_http_get(
    client: httpx.Client,
    url: str,
    *,
    timeout: float = 15.0,
    max_redirects: int = 5,
    resolve_dns: bool = True,
) -> httpx.Response:
    """Executes an HTTP GET validating the initial URL and every redirect hop against SSRF."""
    current_url = validate_public_http_url(url, resolve_dns=resolve_dns)
    for _ in range(max_redirects + 1):
        resp = client.get(current_url, follow_redirects=False, timeout=timeout)
        if resp.is_redirect and "location" in resp.headers:
            next_url = urljoin(current_url, resp.headers["location"])
            current_url = validate_public_http_url(next_url, resolve_dns=resolve_dns)
            continue
        return resp
    raise ValueError(f"Limite máximo de redirecionamentos ({max_redirects}) excedido.")
