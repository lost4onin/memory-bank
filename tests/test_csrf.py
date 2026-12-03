import pytest
from fastapi import Form
from fastapi.testclient import TestClient
from pydantic import SecretStr

from memory_bank.main import create_app
from memory_bank.security.csrf import CsrfTokens
from memory_bank.settings import Settings


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app = create_app(settings)

    @app.post("/echo")
    def echo(name: str = Form("anon")) -> str:
        return name

    @app.post("/json")
    def json_echo() -> str:
        return "ok"

    client = TestClient(app)
    client.get("/healthz")
    return client


def test_a_get_issues_an_http_only_lax_cookie(settings: Settings) -> None:
    response = TestClient(create_app(settings)).get("/healthz")
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("csrf=")
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()


def test_post_without_token_is_forbidden(client: TestClient) -> None:
    response = client.post("/echo", data={"name": "bob"})
    assert response.status_code == 403
    assert response.json()["error"]["kind"] == "forbidden"


def test_form_field_token_passes_and_the_form_still_reaches_the_route(client: TestClient) -> None:
    token = client.cookies["csrf"]
    response = client.post("/echo", data={"name": "bob", "csrf_token": token})
    assert response.status_code == 200
    assert response.json() == "bob"


def test_header_token_passes_for_fetch(client: TestClient) -> None:
    response = client.post("/json", headers={"X-CSRF-Token": client.cookies["csrf"]})
    assert response.status_code == 200


def test_mismatched_or_forged_tokens_fail(client: TestClient) -> None:
    other = CsrfTokens(b"another secret entirely, 32 bytes!").issue()
    assert client.post("/json", headers={"X-CSRF-Token": other}).status_code == 403
    client.cookies.set("csrf", "forged.deadbeef")
    assert client.post("/json", headers={"X-CSRF-Token": "forged.deadbeef"}).status_code == 403


def test_cross_site_requests_are_refused_even_with_a_token(client: TestClient) -> None:
    token = client.cookies["csrf"]
    response = client.post("/json", headers={"X-CSRF-Token": token, "Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


def test_production_uses_a_host_prefixed_secure_cookie() -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        environment="production",
        database_url="postgresql://u:p@localhost/db",
        session_secret=SecretStr("z" * 32),
        cron_secret=SecretStr("c" * 20),
        encryption_master_key=SecretStr("A" * 43 + "="),
    )
    cookie = TestClient(create_app(settings)).get("/healthz").headers["set-cookie"]
    assert cookie.startswith("__Host-csrf=")
    assert "Secure" in cookie
    assert "Path=/" in cookie


def test_token_signature_round_trip() -> None:
    tokens = CsrfTokens(b"k" * 32)
    token = tokens.issue()
    assert tokens.is_valid(token)
    assert not tokens.is_valid(token + "0")
    assert not tokens.is_valid("")
