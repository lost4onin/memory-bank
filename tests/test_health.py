from fastapi.testclient import TestClient

from memory_bank.main import create_app


def test_healthz_says_ok() -> None:
    response = TestClient(create_app()).get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
