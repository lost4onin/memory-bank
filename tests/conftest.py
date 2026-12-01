import pytest

from memory_bank.settings import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, environment="test")  # type: ignore[call-arg]
