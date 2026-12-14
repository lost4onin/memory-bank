from fastapi.testclient import TestClient

from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import browser


def _client(settings: Settings) -> TestClient:
    app = create_app(settings)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("internal detail at /secret/path")

    @app.get("/number/{n}")
    def number(n: int) -> int:
        return n

    return TestClient(app, raise_server_exceptions=False)


def test_unknown_route_has_the_shared_shape(settings: Settings) -> None:
    response = _client(settings).get("/nope")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["kind"] == "not_found"
    assert error["request_id"] == response.headers["X-Request-ID"]


def test_validation_error_hides_pydantic_details(settings: Settings) -> None:
    response = _client(settings).get("/number/abc")
    assert response.status_code == 422
    assert response.json()["error"]["kind"] == "validation"
    assert "int_parsing" not in response.text


def test_crash_is_500_without_internals(settings: Settings) -> None:
    response = _client(settings).get("/boom")
    assert response.status_code == 500
    assert response.json()["error"]["kind"] == "internal"
    assert "secret" not in response.text
    assert "Traceback" not in response.text
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


def test_wrong_method_is_405(settings: Settings) -> None:
    response = _client(settings).post("/healthz")
    assert response.status_code == 405
    assert response.json()["error"]["kind"] == "method_not_allowed"


def test_a_database_that_does_not_answer_is_a_nap_not_a_crash(settings: Settings) -> None:
    """Nothing listens on port 1, so this is the driver's own error, not a made-up one. The
    answer page reads 503 as "later" and keeps the words in its outbox."""
    gone = settings.model_copy(update={"database_url": "postgresql+psycopg://x@127.0.0.1:1/x"})
    response = browser(create_app(gone)).post("/dev/login", data={"name": "ada"})
    assert response.status_code == 503
    assert response.json()["error"]["kind"] == "unavailable"
    assert "127.0.0.1" not in response.text
