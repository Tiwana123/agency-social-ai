"""Block SSRF when fetching website URLs for knowledge extraction."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from fastapi import HTTPException, status

# Schemes we refuse even before DNS
_BLOCKED_SCHEMES = {"file", "ftp", "gopher", "data", "javascript", "dict"}


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip.exploded.startswith("169.254.")  # AWS/GCP metadata / link-local
        or str(ip) == "169.254.169.254"
        or (ip.version == 6 and ip.ipv4_mapped is not None and _is_blocked_ip(ip.ipv4_mapped))
    )


def assert_public_http_url(url: str, *, allow_http: bool = True) -> str:
    """Validate URL is http(s) and does not resolve to private/internal addresses.

    Raises HTTP 400 on unsafe URLs. Returns the normalized URL string.
    """
    raw = (url or "").strip()
    if not raw or len(raw) > 2048:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid URL")

    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme in _BLOCKED_SCHEMES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL scheme not allowed")
    if scheme not in {"http", "https"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only http(s) URLs allowed")
    if scheme == "http" and not allow_http:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="HTTPS required")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL host required")

    if host in {"localhost", "metadata.google.internal"} or host.endswith(".localhost"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL host not allowed")

    # Literal IP in hostname
    try:
        literal = ipaddress.ip_address(host)
        if _is_blocked_ip(literal):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL host not allowed")
        return raw
    except ValueError:
        pass

    # DNS resolve all A/AAAA — block if any address is private/metadata
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="URL host could not be resolved",
        ) from exc

    if not infos:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL host could not be resolved")

    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if _is_blocked_ip(ip):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="URL host not allowed")

    return raw
