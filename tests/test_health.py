from fastapi.testclient import TestClient

from memory_bank.main import create_app
from memory_bank.settings import Settings


def test_healthz_says_ok(settings: Settings) -> None:
    response = TestClient(create_app(settings)).get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
