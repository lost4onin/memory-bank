"""Signing in through an outside account. `OAuthProvider` is the port; `GoogleProvider` runs the
OpenID Connect code flow with PKCE through Authlib's requests client."""

from dataclasses import dataclass
from typing import Protocol

import requests
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.requests_client import OAuth2Session
from pydantic import BaseModel, Field, ValidationError
from requests.adapters import BaseAdapter

TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class Identity:
    provider: str
    subject: str
    display_name: str


@dataclass(frozen=True)
class SignInFailed:
    reason: str


class OAuthProvider(Protocol):
    name: str

    def authorize_url(self, redirect_uri: str, state: str, code_verifier: str) -> str: ...

    def identity(
        self, redirect_uri: str, code: str, code_verifier: str
    ) -> Identity | SignInFailed: ...


class _GoogleProfile(BaseModel):
    sub: str = Field(min_length=1, max_length=64)
    given_name: str | None = None
    name: str | None = None


class GoogleProvider:
    name = "google"
    AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN = "https://oauth2.googleapis.com/token"  # noqa: S105 - a public endpoint
    USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"

    def __init__(self, client_id: str, client_secret: str, adapter: BaseAdapter | None = None):
        self._client_id = client_id
        self._client_secret = client_secret
        self._adapter = adapter

    def _client(self, redirect_uri: str) -> OAuth2Session:
        client = OAuth2Session(
            self._client_id,
            self._client_secret,
            scope="openid profile",
            redirect_uri=redirect_uri,
            code_challenge_method="S256",
        )
        if self._adapter is not None:
            client.mount("https://", self._adapter)
        return client

    def authorize_url(self, redirect_uri: str, state: str, code_verifier: str) -> str:
        url, _ = self._client(redirect_uri).create_authorization_url(
            self.AUTHORIZE, state=state, code_verifier=code_verifier
        )
        return str(url)

    def identity(self, redirect_uri: str, code: str, code_verifier: str) -> Identity | SignInFailed:
        client = self._client(redirect_uri)
        try:
            client.fetch_token(
                self.TOKEN, code=code, code_verifier=code_verifier, timeout=TIMEOUT_SECONDS
            )
            response = client.get(self.USERINFO, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            profile = _GoogleProfile.model_validate_json(response.content)
        except (AuthlibBaseError, requests.RequestException, ValidationError):
            return SignInFailed("provider")
        name = (profile.given_name or profile.name or "friend").strip()[:80] or "friend"
        return Identity(self.name, profile.sub, name)
