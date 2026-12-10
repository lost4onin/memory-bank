import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
from requests.adapters import BaseAdapter

from memory_bank.auth.oauth import GitHubProvider, GoogleProvider, Identity, SignInFailed

CALLBACK = "https://memory.example/auth/google/callback"


class FakeProvider(BaseAdapter):
    """Answers the token and profile endpoints from a script, and keeps what was sent."""

    def __init__(
        self,
        token: tuple[int, object],
        profile: tuple[int, object],
        more: dict[str, tuple[int, object]] | None = None,
    ) -> None:
        super().__init__()
        self.replies = {
            GoogleProvider.TOKEN: token,
            GoogleProvider.USERINFO: profile,
            **(more or {}),
        }
        self.sent: list[requests.PreparedRequest] = []

    def send(  # type: ignore[override]  # keyword options are not needed here
        self, request: requests.PreparedRequest, **kwargs: Any
    ) -> requests.Response:
        self.sent.append(request)
        status, body = self.replies[str(request.url)]
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(body).encode()
        response.headers["content-type"] = "application/json"
        response.url = str(request.url)
        response.request = request
        return response

    def close(self) -> None:
        pass


TOKEN_REPLY = (200, {"access_token": "at", "token_type": "Bearer", "expires_in": 3600})


def test_the_authorize_url_asks_google_for_a_pkce_code() -> None:
    url = GoogleProvider("cid", "secret").authorize_url(CALLBACK, "st", "v" * 48)
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == GoogleProvider.AUTHORIZE
    assert query["client_id"] == ["cid"]
    assert query["redirect_uri"] == [CALLBACK]
    assert query["state"] == ["st"]
    assert query["scope"] == ["openid profile email"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["response_type"] == ["code"]


def test_a_good_code_becomes_the_google_identity() -> None:
    google = FakeProvider(TOKEN_REPLY, (200, {"sub": "1234", "given_name": "Ada", "name": "Ada L"}))
    identity = GoogleProvider("cid", "secret", google).identity(CALLBACK, "code", "v" * 48)
    assert identity == Identity("google", "1234", "Ada")
    token_request = parse_qs(str(google.sent[0].body))
    assert token_request["code"] == ["code"]
    assert token_request["code_verifier"] == ["v" * 48]
    assert google.sent[1].headers["authorization"] == "Bearer at"


def test_google_passes_on_the_email_only_when_verified() -> None:
    for verified, expected in [(True, "ada@example.com"), (False, None)]:
        profile = {"sub": "1", "email": "ada@example.com", "email_verified": verified}
        google = FakeProvider(TOKEN_REPLY, (200, profile))
        identity = GoogleProvider("cid", "secret", google).identity(CALLBACK, "code", "v")
        assert identity == Identity("google", "1", "friend", expected)


def test_a_profile_without_a_name_is_still_welcome() -> None:
    google = FakeProvider(TOKEN_REPLY, (200, {"sub": "1234"}))
    identity = GoogleProvider("cid", "secret", google).identity(CALLBACK, "code", "v")
    assert identity == Identity("google", "1234", "friend")


def test_a_refused_code_is_a_failed_sign_in() -> None:
    google = FakeProvider((400, {"error": "invalid_grant"}), (200, {}))
    assert GoogleProvider("cid", "secret", google).identity(CALLBACK, "x", "v") == SignInFailed(
        "provider"
    )


def test_a_broken_profile_is_a_failed_sign_in() -> None:
    for profile in [(500, {}), (200, {"name": "no subject"})]:
        google = FakeProvider(TOKEN_REPLY, profile)
        result = GoogleProvider("cid", "secret", google).identity(CALLBACK, "x", "v")
        assert result == SignInFailed("provider")


GITHUB_CALLBACK = "https://memory.example/auth/github/callback"


PRIMARY = {"email": "mona@example.com", "primary": True, "verified": True}


def fake_github(
    token: tuple[int, object],
    profile: tuple[int, object],
    emails: tuple[int, object] = (200, [PRIMARY]),
) -> FakeProvider:
    return FakeProvider(
        token,
        (404, {}),
        {GitHubProvider.TOKEN: token, GitHubProvider.USER: profile, GitHubProvider.EMAILS: emails},
    )


def test_the_github_authorize_url_asks_for_a_pkce_code_and_the_email_list() -> None:
    url = GitHubProvider("gid", "secret").authorize_url(GITHUB_CALLBACK, "st", "v" * 48)
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == GitHubProvider.AUTHORIZE
    assert query["client_id"] == ["gid"]
    assert query["redirect_uri"] == [GITHUB_CALLBACK]
    assert query["state"] == ["st"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["scope"] == ["user:email"]


def test_a_good_code_becomes_the_github_identity_by_numeric_id() -> None:
    github = fake_github(TOKEN_REPLY, (200, {"id": 583231, "login": "octocat", "name": "Mona"}))
    identity = GitHubProvider("gid", "secret", github).identity(GITHUB_CALLBACK, "code", "v" * 48)
    assert identity == Identity("github", "583231", "Mona", "mona@example.com")
    token_request = parse_qs(str(github.sent[0].body))
    assert token_request["code_verifier"] == ["v" * 48]
    assert github.sent[0].headers["accept"] == "application/json"
    assert github.sent[1].headers["authorization"] == "Bearer at"
    assert github.sent[1].headers["accept"] == "application/vnd.github+json"


def test_a_github_profile_without_a_name_uses_the_login() -> None:
    for name in [None, "  "]:
        github = fake_github(TOKEN_REPLY, (200, {"id": 7, "login": "octocat", "name": name}))
        identity = GitHubProvider("gid", "secret", github).identity(GITHUB_CALLBACK, "c", "v")
        assert identity == Identity("github", "7", "octocat", "mona@example.com")


def test_github_refusing_the_code_is_a_failed_sign_in() -> None:
    # GitHub answers a bad code with 200 and an error field.
    for token in [(200, {"error": "bad_verification_code"}), (500, {})]:
        github = fake_github(token, (200, {}))
        result = GitHubProvider("gid", "secret", github).identity(GITHUB_CALLBACK, "x", "v")
        assert result == SignInFailed("provider")


def test_a_broken_github_profile_is_a_failed_sign_in() -> None:
    for profile in [(401, {}), (200, {"login": "no-id"}), (200, {"id": 0, "login": "zero"})]:
        github = fake_github(TOKEN_REPLY, profile)
        result = GitHubProvider("gid", "secret", github).identity(GITHUB_CALLBACK, "x", "v")
        assert result == SignInFailed("provider")


def test_github_passes_on_only_the_verified_primary_email() -> None:
    others = [
        {"email": "old@example.com", "primary": False, "verified": True},
        {"email": "mona@example.com", "primary": True, "verified": False},
    ]
    github = fake_github(TOKEN_REPLY, (200, {"id": 7, "login": "octocat"}), (200, others))
    identity = GitHubProvider("gid", "secret", github).identity(GITHUB_CALLBACK, "c", "v")
    assert identity == Identity("github", "7", "octocat", None)


def test_an_unreadable_github_email_list_is_a_failed_sign_in() -> None:
    for emails in [(403, {}), (200, {"not": "a list"})]:
        github = fake_github(TOKEN_REPLY, (200, {"id": 7, "login": "octocat"}), emails)
        result = GitHubProvider("gid", "secret", github).identity(GITHUB_CALLBACK, "c", "v")
        assert result == SignInFailed("provider")
