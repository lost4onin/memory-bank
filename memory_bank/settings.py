"""Typed settings, validated once at startup. Secrets are never printed."""

import secrets
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env.local", env_file_encoding="utf-8", extra="ignore", frozen=True
    )

    environment: Environment = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: str = "sqlite:///./memory_bank.db"
    # Outside production a random secret per process is fine: tokens reset on restart.
    session_secret: SecretStr = Field(
        default_factory=lambda: SecretStr(secrets.token_urlsafe(32)), min_length=32
    )

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @model_validator(mode="after")
    def _production_needs_postgres(self) -> "Settings":
        if self.is_production and not self.database_url.startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_URL must point at Postgres in production")
        if self.is_production and "session_secret" not in self.model_fields_set:
            raise ValueError("SESSION_SECRET is required in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"
