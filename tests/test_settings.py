import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from memory_bank.main import create_app
from memory_bank.settings import Environment, Settings


def test_unknown_environment_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "staging-ish")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize(("environment", "status"), [("development", 200), ("production", 404)])
def test_api_docs_exist_only_outside_production(environment: Environment, status: int) -> None:
    settings = Settings(_env_file=None, environment=environment)  # type: ignore[call-arg]
    assert TestClient(create_app(settings)).get("/openapi.json").status_code == status
