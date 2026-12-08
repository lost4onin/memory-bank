import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import requests
from requests.adapters import BaseAdapter

from memory_bank.auth.oauth import GoogleProvider, Identity, SignInFailed

CALLBACK = "https://memory.example/auth/google/callback"


class FakeGoogle(BaseAdapter):
    """Answers the token and userinfo endpoints from a script, and keeps what was sent."""

    def __init__(self, token: tuple[int, object], profile: tuple[int, object]) -> None:
        super().__init__()
        self.replies = {GoogleProvider.TOKEN: token, GoogleProvider.USERINFO: profile}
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
    assert query["scope"] == ["openid profile"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["response_type"] == ["code"]


def test_a_good_code_becomes_the_google_identity() -> None:
    google = FakeGoogle(TOKEN_REPLY, (200, {"sub": "1234", "given_name": "Ada", "name": "Ada L"}))
    identity = GoogleProvider("cid", "secret", google).identity(CALLBACK, "code", "v" * 48)
    assert identity == Identity("google", "1234", "Ada")
    token_request = parse_qs(str(google.sent[0].body))
    assert token_request["code"] == ["code"]
    assert token_request["code_verifier"] == ["v" * 48]
    assert google.sent[1].headers["authorization"] == "Bearer at"


def test_a_profile_without_a_name_is_still_welcome() -> None:
    google = FakeGoogle(TOKEN_REPLY, (200, {"sub": "1234"}))
    identity = GoogleProvider("cid", "secret", google).identity(CALLBACK, "code", "v")
    assert identity == Identity("google", "1234", "friend")


def test_a_refused_code_is_a_failed_sign_in() -> None:
    google = FakeGoogle((400, {"error": "invalid_grant"}), (200, {}))
    assert GoogleProvider("cid", "secret", google).identity(CALLBACK, "x", "v") == SignInFailed(
        "provider"
    )


def test_a_broken_profile_is_a_failed_sign_in() -> None:
    for profile in [(500, {}), (200, {"name": "no subject"})]:
        google = FakeGoogle(TOKEN_REPLY, profile)
        result = GoogleProvider("cid", "secret", google).identity(CALLBACK, "x", "v")
        assert result == SignInFailed("provider")
