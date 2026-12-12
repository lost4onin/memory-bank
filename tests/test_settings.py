import base64

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from memory_bank.main import create_app
from memory_bank.settings import Environment, Settings

KEY = base64.urlsafe_b64encode(bytes(32)).decode()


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
        cron_secret=SecretStr("c" * 20),
        encryption_master_key=SecretStr(KEY),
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


def test_a_startup_error_names_the_setting_and_quotes_no_value() -> None:
    with pytest.raises(ValidationError, match="VAPID_SUBJECT is required") as caught:
        Settings(_env_file=None, vapid_public_key="pub-value", vapid_private_key="hush-value")  # type: ignore[call-arg, arg-type]
    assert "pub-value" not in str(caught.value)
    assert "hush-value" not in str(caught.value)


def test_secrets_do_not_leak_through_repr() -> None:
    settings = Settings(_env_file=None, session_secret=SecretStr("y" * 40))  # type: ignore[call-arg]
    assert "y" * 40 not in repr(settings)


@pytest.mark.parametrize("key", ["not base64!", base64.urlsafe_b64encode(bytes(16)).decode()])
def test_a_malformed_master_key_fails_fast(key: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, encryption_master_key=SecretStr(key))  # type: ignore[call-arg]


def test_production_requires_a_master_key() -> None:
    with pytest.raises(ValidationError, match="ENCRYPTION_MASTER_KEY"):
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            environment="production",
            database_url="postgresql://u:p@localhost/db",
            session_secret=SecretStr("x" * 32),
            cron_secret=SecretStr("c" * 20),
        )


def test_the_master_key_decodes_to_raw_bytes() -> None:
    settings = Settings(_env_file=None, encryption_master_key=SecretStr(KEY))  # type: ignore[call-arg]
    assert settings.master_key == bytes(32)
    assert KEY not in repr(settings)


def test_production_requires_a_cron_secret() -> None:
    with pytest.raises(ValidationError, match="CRON_SECRET"):
        Settings(  # type: ignore[call-arg]
            _env_file=None,
            environment="production",
            database_url="postgresql://u:p@localhost/db",
            session_secret=SecretStr("x" * 32),
            encryption_master_key=SecretStr(KEY),
        )


def test_the_suite_never_reads_the_local_env_file() -> None:
    assert Settings.model_config["env_file"] is None


LLM = {"llm_base_url": "https://llm.example/v1", "llm_model": "m", "llm_api_key": "sk-test"}


@pytest.mark.parametrize("missing", list(LLM))
def test_the_llm_settings_come_as_a_set(missing: str) -> None:
    partial = {name: value for name, value in LLM.items() if name != missing}
    with pytest.raises(ValidationError, match="set together"):
        Settings(_env_file=None, **partial)  # type: ignore[call-arg, arg-type]


def test_the_llm_is_only_reached_over_https() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(LLM | {"llm_base_url": "http://llm.example/v1"}))  # type: ignore[call-arg, arg-type]


def test_the_app_wires_a_question_generator_only_when_the_llm_is_set() -> None:
    blank = {name: "" for name in LLM}
    assert create_app(Settings(_env_file=None, **blank)).state.question_generator is None  # type: ignore[call-arg, arg-type]
    wired = create_app(Settings(_env_file=None, **LLM, llm_reasoning_effort="low"))  # type: ignore[call-arg, arg-type]
    assert wired.state.question_generator is not None


def test_github_keys_come_in_pairs() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, github_client_id="gid")  # type: ignore[call-arg]


MAIL = {
    "resend_api_key": "re_x",
    "email_from": "Cherish it <hi@cherish.test>",
    "public_url": "https://cherish.test",
}


def test_mail_values_come_together_and_switch_the_email_door_on() -> None:
    with pytest.raises(ValidationError, match="set together"):
        Settings(_env_file=None, resend_api_key="re_x")  # type: ignore[call-arg, arg-type]
    assert create_app(Settings(_env_file=None)).state.passwords is None  # type: ignore[call-arg]
    wired = create_app(Settings(_env_file=None, **MAIL))  # type: ignore[call-arg, arg-type]
    assert wired.state.passwords is not None
    assert wired.state.email_sender is not None


def test_emailed_links_point_at_https_in_production() -> None:
    production = MAIL | {
        "public_url": "http://cherish.test",
        "environment": "production",
        "database_url": "postgresql://u:p@h/d",
        "session_secret": "s" * 32,
        "cron_secret": "c" * 16,
        "encryption_master_key": "A" * 43 + "=",
    }
    with pytest.raises(ValidationError, match="https"):
        Settings(_env_file=None, **production)  # type: ignore[call-arg, arg-type]
