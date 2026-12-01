import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from memory_bank.main import create_app
from memory_bank.settings import Environment, Settings


def test_unknown_environment_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "staging-ish")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize(("environment", "status"), [("development", 200), ("production", 404)])
def test_api_docs_exist_only_outside_production(environment: Environment, status: int) -> None:
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        environment=environment,
        database_url="postgresql://u:p@localhost/db",
        session_secret=SecretStr("x" * 32),
    )
    assert TestClient(create_app(settings)).get("/openapi.json").status_code == status


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_neon_urls_get_the_psycopg_driver(scheme: str) -> None:
    url = f"{scheme}://u:p@ep-x.neon.tech/db?sslmode=require"
    settings = Settings(_env_file=None, database_url=url)  # type: ignore[call-arg]
    assert settings.database_url == "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require"


def test_production_refuses_sqlite() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", database_url="sqlite:///x.db")  # type: ignore[call-arg]


def test_production_requires_a_real_session_secret() -> None:
    url = "postgresql://u:p@localhost/db"
    with pytest.raises(ValidationError, match="SESSION_SECRET"):
        Settings(_env_file=None, environment="production", database_url=url)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            environment="production",
            database_url=url,
            session_secret=SecretStr("short"),
        )


def test_secrets_do_not_leak_through_repr() -> None:
    settings = Settings(_env_file=None, session_secret=SecretStr("y" * 40))  # type: ignore[call-arg]
    assert "y" * 40 not in repr(settings)
