"""Typed settings, validated once at startup. Secrets are never printed."""

import base64
import binascii
import re
import secrets
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from memory_bank.images.blob import TOKEN_PATTERN
from memory_bank.questions.generator import ReasoningEffort

Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env.local",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,  # a startup error lands in the logs; it must not quote values
    )

    environment: Environment = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    database_url: str = "sqlite:///./memory_bank.db"
    # Outside production a random secret per process is fine: tokens reset on restart.
    session_secret: SecretStr = Field(
        default_factory=lambda: SecretStr(secrets.token_urlsafe(32)), min_length=32
    )
    # 32 random bytes, base64url encoded (see .env.example for a one-liner).
    encryption_master_key: SecretStr = Field(
        default_factory=lambda: SecretStr(
            base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        )
    )

    # Vercel sends it as a bearer token to the cron endpoint. Unset: the endpoint stays shut.
    cron_secret: SecretStr | None = Field(default=None, min_length=16)
    # Web push reminders (python tasks.py vapid). Both or neither; unset keeps reminders off.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    # Who push services can contact about this app: a mailto: or https: address.
    vapid_subject: str | None = Field(default=None, pattern=r"^(mailto:|https://)\S+$")

    # Google sign-in (OAuth web client). Both or neither; unset hides the Google button.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # GitHub sign-in (OAuth app). Both or neither; unset hides the GitHub button.
    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None
    # Email and password sign-in: Resend sends the links. All three or none; unset hides it.
    resend_api_key: SecretStr | None = None
    email_from: str | None = Field(default=None, pattern=r"^[^\r\n]*<?[^@\s<>]+@[^@\s<>]+>?$")
    # Where emailed links point: this site's own address, never taken from a request.
    public_url: str | None = Field(default=None, pattern=r"^https?://[^/\s]+$")
    # LLM question top-up, the same provider and names as excuse-generator. All three or none.
    llm_base_url: str | None = Field(default=None, pattern=r"^https://\S+$")
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_reasoning_effort: ReasoningEffort | None = None
    # Private Vercel Blob store for photos. Unset: photos stay in Postgres, smaller and fewer.
    blob_read_write_token: SecretStr | None = None

    @field_validator(
        "vapid_public_key",
        "vapid_private_key",
        "vapid_subject",
        "google_client_id",
        "google_client_secret",
        "github_client_id",
        "github_client_secret",
        "resend_api_key",
        "email_from",
        "public_url",
        "llm_base_url",
        "llm_model",
        "llm_api_key",
        "llm_reasoning_effort",
        "blob_read_write_token",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        return value or None

    @field_validator("blob_read_write_token")
    @classmethod
    def _blob_token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and re.match(TOKEN_PATTERN, value.get_secret_value()) is None:
            raise ValueError("BLOB_READ_WRITE_TOKEN is not a Vercel Blob read-write token")
        return value

    @field_validator("encryption_master_key")
    @classmethod
    def _thirty_two_bytes(cls, value: SecretStr) -> SecretStr:
        try:
            raw = base64.urlsafe_b64decode(value.get_secret_value().encode())
        except (binascii.Error, ValueError):
            raise ValueError("ENCRYPTION_MASTER_KEY must be base64") from None
        if len(raw) != 32:
            raise ValueError("ENCRYPTION_MASTER_KEY must decode to 32 bytes")
        return value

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
        if self.is_production and self.cron_secret is None:
            raise ValueError("CRON_SECRET is required in production")
        if self.is_production and "encryption_master_key" not in self.model_fields_set:
            raise ValueError("ENCRYPTION_MASTER_KEY is required in production")
        if (self.vapid_public_key is None) != (self.vapid_private_key is None):
            raise ValueError("VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY are set together")
        if self.vapid_private_key is not None and self.vapid_subject is None:
            raise ValueError("VAPID_SUBJECT is required with the VAPID keys")
        if (self.google_client_id is None) != (self.google_client_secret is None):
            raise ValueError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set together")
        if (self.github_client_id is None) != (self.github_client_secret is None):
            raise ValueError("GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET are set together")
        mail = (self.resend_api_key, self.email_from, self.public_url)
        if any(v is None for v in mail) and any(v is not None for v in mail):
            raise ValueError("RESEND_API_KEY, EMAIL_FROM and PUBLIC_URL are set together")
        if self.is_production and self.public_url and not self.public_url.startswith("https://"):
            raise ValueError("PUBLIC_URL must be https in production")
        llm = (self.llm_base_url, self.llm_model, self.llm_api_key)
        if any(v is None for v in llm) and any(v is not None for v in llm):
            raise ValueError("LLM_BASE_URL, LLM_MODEL and LLM_API_KEY are set together")
        return self

    @property
    def master_key(self) -> bytes:
        return base64.urlsafe_b64decode(self.encryption_master_key.get_secret_value().encode())

    @property
    def is_production(self) -> bool:
        return self.environment == "production"
