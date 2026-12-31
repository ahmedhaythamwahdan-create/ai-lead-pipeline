"""Fetching untrusted URLs without letting them reach private networks (SSRF)."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

MAX_REDIRECTS = 5


class UnsafeURL(ValueError):
    pass


def resolve_public(url: str) -> tuple[str, str]:
    """Return (hostname, ip) if every address for the host is public, else raise UnsafeURL."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise UnsafeURL("URL must start with http:// or https://")
    if parts.username or parts.password:
        raise UnsafeURL("URLs with credentials are blocked.")
    host = parts.hostname
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError) as exc:
        raise UnsafeURL("Could not resolve hostname.") from exc
    addresses = [ipaddress.ip_address(info[4][0]) for info in infos]
    for ip in addresses:
        mapped = getattr(ip, "ipv4_mapped", None) or ip
        if not mapped.is_global or mapped.is_multicast:
            raise UnsafeURL(f"Blocked non-public IP address ({ip}).")
    return host, str(addresses[0])


def safe_get(client: httpx.Client, url: str, max_bytes: int) -> tuple[int, str, str]:
    """GET a public URL. Returns (status, content_type, text).

    Every redirect hop is checked, and the connection goes to the address that was
    checked, so DNS cannot change between the check and the request.
    """
    for _ in range(MAX_REDIRECTS + 1):
        host, ip = resolve_public(url)
        parts = urlsplit(url)
        netloc = f"[{ip}]" if ":" in ip else ip
        if parts.port:
            netloc += f":{parts.port}"
        request = client.build_request(
            "GET",
            urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, "")),
            headers={"Host": parts.netloc},
            extensions={"sni_hostname": host},
        )
        response = client.send(request, stream=True, follow_redirects=False)
        try:
            location = response.headers.get("location")
            if response.is_redirect and location:
                url = urljoin(url, location)
                continue
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) >= max_bytes:
                    break
            encoding = response.charset_encoding or "utf-8"
            try:
                text = bytes(body[:max_bytes]).decode(encoding, errors="replace")
            except LookupError:
                text = bytes(body[:max_bytes]).decode("utf-8", errors="replace")
            return response.status_code, response.headers.get("content-type", ""), text
        finally:
            response.close()
    raise UnsafeURL("Too many redirects.")
