import re

from fastapi.testclient import TestClient

from memory_bank.main import create_app
from memory_bank.settings import Settings


def test_every_response_carries_the_security_headers(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    for path in ("/healthz", "/missing"):
        headers = client.get(path).headers
        assert headers["Strict-Transport-Security"].startswith("max-age=")
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert headers["Referrer-Policy"] == "no-referrer"
        assert "camera=()" in headers["Permissions-Policy"]
        csp = headers["Content-Security-Policy"]
        assert "frame-ancestors 'none'" in csp
        assert "unsafe-inline" not in csp
        assert "unsafe-eval" not in csp


def test_csp_nonce_is_fresh_per_request(settings: Settings) -> None:
    client = TestClient(create_app(settings))

    def nonce() -> str:
        csp = client.get("/healthz").headers["Content-Security-Policy"]
        match = re.search(r"'nonce-([A-Za-z0-9_-]{16,})'", csp)
        assert match is not None
        return match.group(1)

    assert nonce() != nonce()


def test_no_cors_headers_are_offered(settings: Settings) -> None:
    response = TestClient(create_app(settings)).get(
        "/healthz", headers={"Origin": "https://evil.example"}
    )
    assert "access-control-allow-origin" not in response.headers
