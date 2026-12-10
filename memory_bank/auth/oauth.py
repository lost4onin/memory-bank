"""Signing in through an outside account. `OAuthProvider` is the port; `GoogleProvider` and
`GitHubProvider` run the code flow with PKCE through Authlib's requests client."""

from dataclasses import dataclass
from typing import ClassVar, Protocol

import requests
from authlib.common.errors import AuthlibBaseError
from authlib.integrations.requests_client import OAuth2Session
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from requests.adapters import BaseAdapter

TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class Identity:
    provider: str
    subject: str
    display_name: str
    verified_email: str | None = None


@dataclass(frozen=True)
class SignInFailed:
    reason: str


class OAuthProvider(Protocol):
    name: str

    def authorize_url(self, redirect_uri: str, state: str, code_verifier: str) -> str: ...

    def identity(
        self, redirect_uri: str, code: str, code_verifier: str
    ) -> Identity | SignInFailed: ...


def _pkce_client(
    client_id: str,
    client_secret: str,
    scope: str,
    redirect_uri: str,
    adapter: BaseAdapter | None,
) -> OAuth2Session:
    client = OAuth2Session(
        client_id,
        client_secret,
        scope=scope,
        redirect_uri=redirect_uri,
        code_challenge_method="S256",
    )
    if adapter is not None:
        client.mount("https://", adapter)
    return client


def _display_name(*candidates: str | None) -> str:
    name = next((c for c in candidates if c and c.strip()), "friend")
    return name.strip()[:80]


class _GoogleProfile(BaseModel):
    sub: str = Field(min_length=1, max_length=64)
    given_name: str | None = None
    name: str | None = None
    email: str | None = Field(default=None, max_length=320)
    email_verified: bool = False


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
        return _pkce_client(
            self._client_id,
            self._client_secret,
            "openid profile email",
            redirect_uri,
            self._adapter,
        )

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
        email = profile.email if profile.email_verified else None
        name = _display_name(profile.given_name, profile.name)
        return Identity(self.name, profile.sub, name, email)


class _GitHubProfile(BaseModel):
    id: int = Field(gt=0)
    login: str = Field(min_length=1, max_length=39)
    name: str | None = None


class _GitHubEmail(BaseModel):
    email: str = Field(max_length=320)
    primary: bool
    verified: bool


_GitHubEmails = TypeAdapter(list[_GitHubEmail])


class GitHubProvider:
    """A GitHub OAuth app reading the profile and the email list (`user:email`). The subject is
    the numeric id, because a login can be renamed and then claimed by someone else."""

    name = "github"
    AUTHORIZE = "https://github.com/login/oauth/authorize"
    TOKEN = "https://github.com/login/oauth/access_token"  # noqa: S105 - a public endpoint
    USER = "https://api.github.com/user"
    EMAILS = "https://api.github.com/user/emails"
    API_HEADERS: ClassVar[dict[str, str]] = {"Accept": "application/vnd.github+json"}

    def __init__(self, client_id: str, client_secret: str, adapter: BaseAdapter | None = None):
        self._client_id = client_id
        self._client_secret = client_secret
        self._adapter = adapter

    def _client(self, redirect_uri: str) -> OAuth2Session:
        return _pkce_client(
            self._client_id, self._client_secret, "user:email", redirect_uri, self._adapter
        )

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
            response = client.get(self.USER, headers=self.API_HEADERS, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            profile = _GitHubProfile.model_validate_json(response.content)
            response = client.get(self.EMAILS, headers=self.API_HEADERS, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            emails = _GitHubEmails.validate_json(response.content)
        except (AuthlibBaseError, requests.RequestException, ValidationError):
            return SignInFailed("provider")
        email = next((e.email for e in emails if e.primary and e.verified), None)
        name = _display_name(profile.name, profile.login)
        return Identity(self.name, str(profile.id), name, email)
