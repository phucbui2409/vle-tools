"""Strict Domain Allowlist, SSRF URL Guard and URL Canonicalization for VLE-Tool."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from backend.core.config import get_settings

TRACKING_QUERY_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
}


class SSRFBlockedError(ValueError):
    """Nem ra khi URL vi pham Strict Domain Allowlist hoac tro ve dia chi noi bo."""


def _is_forbidden_ip(ip_str: str) -> bool:
    """Tra True neu dia chi IP thuoc dai loopback, private, link-local, multicast hoac reserved."""
    ip_obj = ipaddress.ip_address(ip_str)
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def validate_vle_url(
    url: str,
    *,
    allow_media_hosts: bool = False,
    resolve_dns: bool = False,
    allowed_hosts_override: set[str] | None = None,
) -> str:
    """Kiem chung URL thuoc Allowlist HTTPS va khong bi tan cong SSRF.

    - Chi cho phep luoc do ``https``.
    - Chan tuyet doi userinfo (``user:pass@host``), IP literal, ten mien gia mao.
    - Neu ``resolve_dns=True``, giai phan giai DNS va chan moi IP noi bo (127.0.0.0/8, 10/8, 169.254.169.254, ...).
    """
    if not url or not isinstance(url, str):
        raise SSRFBlockedError("URL trong hoac khong hop le.")

    cleaned = url.strip()
    if any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        raise SSRFBlockedError("URL chua ky tu dieu khien khong hop le.")

    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme != "https":
        raise SSRFBlockedError(f"Chi cho phep luoc do HTTPS, tu choi '{scheme or 'empty'}'.")

    if parsed.username or parsed.password:
        raise SSRFBlockedError("Tu choi URL co chua thong tin dang nhap (userinfo '@').")

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise SSRFBlockedError("URL thieu hostname.")

    if _is_ip_literal(hostname):
        raise SSRFBlockedError(f"Tu choi truy cap truc tiep bang dia chi IP: {hostname}")

    if parsed.port is not None and parsed.port != 443:
        raise SSRFBlockedError(f"Chi cho phep cong HTTPS 443, tu choi cong {parsed.port}.")

    if allowed_hosts_override is not None:
        allowed_hosts = {h.strip().lower().rstrip(".") for h in allowed_hosts_override if h.strip()}
    else:
        settings = get_settings()
        if allow_media_hosts:
            allowed_hosts = settings.allowed_media_hosts
        else:
            allowed_hosts = {settings.vle_allowed_host.strip().lower().rstrip(".")}

    if hostname not in allowed_hosts:
        raise SSRFBlockedError(
            f"Ten mien '{hostname}' khong nam trong danh sach cho phep ({sorted(allowed_hosts)})."
        )

    if resolve_dns:
        try:
            addr_infos = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SSRFBlockedError(f"Khong the phan giai DNS cho '{hostname}'.") from exc
        for info in addr_infos:
            resolved_ip = info[4][0]
            if _is_forbidden_ip(resolved_ip):
                raise SSRFBlockedError(
                    f"DNS cua '{hostname}' tro ve IP noi bo bi cam: {resolved_ip}"
                )

    return cleaned


def canonicalize_vle_url(
    url: str,
    *,
    base_url: str | None = None,
    allow_media_hosts: bool = False,
    resolve_dns: bool = False,
    allowed_hosts_override: set[str] | None = None,
) -> str:
    """Chuan hoa URL phuc vu VisitedURLs deduplication va kiem chung Allowlist SSRF."""
    resolved = urljoin(base_url, url.strip()) if base_url else url.strip()
    validated = validate_vle_url(
        resolved,
        allow_media_hosts=allow_media_hosts,
        resolve_dns=resolve_dns,
        allowed_hosts_override=allowed_hosts_override,
    )
    parsed = urlsplit(validated)

    hostname = (parsed.hostname or "").lower().rstrip(".")
    path = parsed.path or "/"
    # Loai bo dau '/' thua o cuoi (tru duong dan goc '/')
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    # Sap xep tham so query theo thu tu tu dien & bo tracking params
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    query_pairs.sort(key=lambda pair: (pair[0], pair[1]))
    canonical_query = urlencode(query_pairs, doseq=True)

    # Bo fragment (#...)
    return urlunsplit(("https", hostname, path, canonical_query, ""))


def is_allowed_vle_url(url: str, *, allow_media_hosts: bool = False) -> bool:
    """Ham boolean tien dung cho Playwright page.route va bo loc crawler."""
    try:
        validate_vle_url(url, allow_media_hosts=allow_media_hosts, resolve_dns=False)
        return True
    except SSRFBlockedError:
        return False
