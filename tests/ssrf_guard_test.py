"""Kiem thu bo loc Strict Domain Allowlist, SSRF URL Guard va URL Canonicalization."""

import socket
import pytest

from backend.core.url_guard import (
    SSRFBlockedError,
    canonicalize_vle_url,
    is_allowed_vle_url,
    validate_vle_url,
)


def test_allows_valid_vle_hcmue_urls() -> None:
    url = "https://vle.hcmue.edu.vn/courses/courses/mycourses"
    assert validate_vle_url(url) == url
    assert is_allowed_vle_url(url) is True


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://vle.hcmue.edu.vn/courses/courses/mycourses",
        "file:///etc/passwd",
        "ftp://vle.hcmue.edu.vn/file.pdf",
        "gopher://127.0.0.1:6379/_INFO",
        "javascript:alert(1)",
        "https://127.0.0.1/admin",
        "https://[::1]/admin",
        "https://10.0.0.1/internal",
        "https://192.168.1.1/router",
        "https://169.254.169.254/latest/meta-data/",
        "https://localhost/api/v1/health",
        "https://vle.hcmue.edu.vn.evil.com/courses",
        "https://evil-vle.hcmue.edu.vn/courses",
        "https://vle.hcmue.edu.vn@evil.com/courses",
        "https://vle.hcmue.edu.vn:8443/courses",
        "https://vle.hcmue.edu.vn/courses\r\nX-Injected: 1",
    ],
)
def test_blocks_ssrf_and_malicious_urls(bad_url: str) -> None:
    assert is_allowed_vle_url(bad_url) is False
    with pytest.raises(SSRFBlockedError):
        validate_vle_url(bad_url)


def test_blocks_dns_rebinding_to_private_ips(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_getaddrinfo(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(SSRFBlockedError, match="IP noi bo"):
        validate_vle_url("https://vle.hcmue.edu.vn/courses", resolve_dns=True)

    def fake_public_dns(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("14.161.42.100", 443))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_public_dns)
    assert validate_vle_url("https://vle.hcmue.edu.vn/courses", resolve_dns=True)


def test_extra_media_host_allowlist_only_when_enabled() -> None:
    media_url = "https://cdn.hcmue.edu.vn/videos/lecture1.mp4"
    with pytest.raises(SSRFBlockedError):
        validate_vle_url(media_url, allow_media_hosts=False)

    assert (
        validate_vle_url(
            media_url,
            allowed_hosts_override={"vle.hcmue.edu.vn", "cdn.hcmue.edu.vn"},
        )
        == media_url
    )


def test_canonicalize_url_normalizes_relative_query_and_fragment() -> None:
    base = "https://vle.hcmue.edu.vn/courses/101/index"
    c1 = canonicalize_vle_url("../101/lesson/?b=2&utm_source=x&a=1#section2", base_url=base)
    c2 = canonicalize_vle_url("https://VLE.HCMUE.EDU.VN/courses/101/lesson?a=1&b=2#top")
    assert c1 == c2 == "https://vle.hcmue.edu.vn/courses/101/lesson?a=1&b=2"

    # Relative path trying to escape to external host must be blocked
    with pytest.raises(SSRFBlockedError):
        canonicalize_vle_url("https://evil.com/phish", base_url=base)
