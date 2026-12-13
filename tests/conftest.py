import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, make_url, text
from sqlalchemy.orm import Session

from memory_bank.db.engine import make_engine, make_session_factory
from memory_bank.settings import Settings

ROOT = Path(__file__).resolve().parent.parent
# Importing `memory_bank.main` builds the app from Settings(); a developer's .env.local (real
# database, push keys) must never reach the suite, so the file is switched off for the session.
Settings.model_config["env_file"] = None


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "postgres: needs TEST_DATABASE_URL (a real Postgres)")


def _wipe(url: str) -> None:
    if make_url(url).host not in {"localhost", "127.0.0.1"}:
        pytest.exit("TEST_DATABASE_URL is wiped before every test: local databases only", 2)
    engine = make_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """An empty database per test: a SQLite file, or the Postgres in TEST_DATABASE_URL."""
    postgres = os.environ.get("TEST_DATABASE_URL")
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        environment="test",
        database_url=postgres or f"sqlite:///{tmp_path / 'test.db'}",
    )
    if postgres:
        _wipe(settings.database_url)
    return settings


def migrate(engine: Engine) -> None:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["engine"] = engine
    command.upgrade(config, "head")


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    engine = make_engine(settings.database_url)
    migrate(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    with make_session_factory(engine)() as session:
        yield session
