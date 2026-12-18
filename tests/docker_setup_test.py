"""Kiem thu ha tang Docker: FastAPI healthcheck, Caddy HTTPS proxy, SSE & OWASP headers."""

from pathlib import Path
import sys
import httpx


def test_caddyfile_configuration() -> None:
    caddyfile = Path("/app/Caddyfile")
    assert caddyfile.exists(), "Caddyfile must be mounted at /app/Caddyfile"
    content = caddyfile.read_text(encoding="utf-8")
    assert "flush_interval -1" in content, "Caddyfile must disable buffering for SSE"
    assert "X-Content-Type-Options" in content, "Missing X-Content-Type-Options header"
    assert "X-Frame-Options" in content, "Missing X-Frame-Options header"
    assert "Strict-Transport-Security" in content, "Missing HSTS header"
    assert "-Server" in content, "Server header should be stripped"


def test_fastapi_direct_health() -> None:
    resp = httpx.get("http://127.0.0.1:8000/api/v1/health", timeout=5.0)
    assert resp.status_code == 200, f"Unexpected status: {resp.status_code}"
    data = resp.json()
    assert data["status"] == "ok"
    assert data["db"] == "ok"
    assert data["redis"] == "ok"


def test_caddy_https_proxy_and_security_headers() -> None:
    with httpx.Client(verify=False, timeout=5.0) as client:
        api_resp = client.get("https://caddy/api/v1/health")
        assert api_resp.status_code == 200
        assert api_resp.json()["status"] == "ok"

        headers = {k.lower(): v for k, v in api_resp.headers.items()}
        assert headers.get("x-content-type-options") == "nosniff"
        assert headers.get("x-frame-options") == "DENY"
        assert headers.get("referrer-policy") == "no-referrer"
        assert "max-age=" in headers.get("strict-transport-security", "")
        assert "server" not in headers, f"Server header leaked: {headers.get('server')}"

        static_resp = client.get("https://caddy/")
        assert static_resp.status_code == 200
        assert "VLE-Tool" in static_resp.text


if __name__ == "__main__":
    try:
        test_caddyfile_configuration()
        test_fastapi_direct_health()
        test_caddy_https_proxy_and_security_headers()
        print("=== ALL DOCKER SETUP TESTS PASSED 100% ===")
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        sys.exit(1)
