from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from memory_bank.auth.oauth import Identity, SignInFailed
from memory_bank.db.models import LinkedIdentity, User
from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import browser


class FakeProvider:
    name = "google"

    def __init__(self, result: Identity | SignInFailed) -> None:
        self.result = result
        self.exchanged: list[tuple[str, str, str]] = []

    def authorize_url(self, redirect_uri: str, state: str, code_verifier: str) -> str:
        return f"https://provider.example/auth?state={state}&redirect_uri={redirect_uri}"

    def identity(self, redirect_uri: str, code: str, code_verifier: str) -> Identity | SignInFailed:
        self.exchanged.append((redirect_uri, code, code_verifier))
        return self.result


ADA = Identity("google", "g-1", "Ada")


def _app(settings: Settings, provider: FakeProvider) -> FastAPI:
    app = create_app(settings)
    app.state.oauth_providers = {"google": provider}
    return app


def _started(app: FastAPI) -> tuple[TestClient, str]:
    client = browser(app)
    start = client.get("/auth/google")
    assert start.status_code == 303
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    return client, state


@pytest.mark.usefixtures("engine")
def test_start_sends_the_browser_to_the_provider_with_a_state(settings: Settings) -> None:
    client, state = _started(_app(settings, FakeProvider(ADA)))
    assert len(state) >= 24
    assert client.cookies["oauth"].startswith(state + ".")


def test_a_matching_callback_opens_an_account_and_a_session(
    settings: Settings, db: Session
) -> None:
    provider = FakeProvider(ADA)
    app = _app(settings, provider)
    client, state = _started(app)
    done = client.get(f"/auth/google/callback?code=c0de&state={state}")
    assert done.status_code == 303
    assert done.headers["location"] == "/today"
    assert "oauth" not in client.cookies
    assert client.get("/today").status_code == 200
    redirect_uri, code, verifier = provider.exchanged[0]
    assert (redirect_uri, code) == ("http://testserver/auth/google/callback", "c0de")
    assert len(verifier) >= 43
    user = db.scalar(select(User).join(LinkedIdentity).where(LinkedIdentity.subject == "g-1"))
    assert user is not None
    assert user.display_name == "Ada"


def test_signing_in_again_finds_the_same_account(settings: Settings, db: Session) -> None:
    app = _app(settings, FakeProvider(ADA))
    for _ in range(2):
        client, state = _started(app)
        client.get(f"/auth/google/callback?code=c&state={state}")
    assert db.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.usefixtures("engine")
def test_a_forged_or_missing_state_signs_nobody_in(settings: Settings) -> None:
    provider = FakeProvider(ADA)
    app = _app(settings, provider)
    client, _ = _started(app)
    for query in ["code=c&state=forged", "code=c", "state=x", "error=access_denied"]:
        failed = client.get(f"/auth/google/callback?{query}")
        assert failed.headers["location"] == "/?signin=failed"
    stranger = browser(app).get("/auth/google/callback?code=c&state=anything")
    assert stranger.headers["location"] == "/?signin=failed"
    assert provider.exchanged == []
    assert client.get("/today").status_code in (303, 401)


@pytest.mark.usefixtures("engine")
def test_a_provider_failure_lands_on_the_front_door_with_a_note(settings: Settings) -> None:
    app = _app(settings, FakeProvider(SignInFailed("provider")))
    client, state = _started(app)
    failed = client.get(f"/auth/google/callback?code=c&state={state}")
    assert failed.headers["location"] == "/?signin=failed"
    assert "did not go through" in client.get("/?signin=failed").text


@pytest.mark.usefixtures("engine")
def test_an_unknown_provider_is_not_found(settings: Settings) -> None:
    client = browser(_app(settings, FakeProvider(ADA)))
    assert client.get("/auth/myspace").status_code == 404
    assert client.get("/auth/myspace/callback?code=c&state=s").status_code == 404


@pytest.mark.usefixtures("engine")
def test_the_google_button_shows_only_when_google_is_set_up(settings: Settings) -> None:
    assert "Continue with Google" not in browser(create_app(settings)).get("/").text
    google = settings.model_copy(
        update={"google_client_id": "cid", "google_client_secret": SecretStr("secret")}
    )
    assert "Continue with Google" in browser(create_app(google)).get("/").text


@pytest.mark.usefixtures("engine")
def test_production_hands_google_an_https_callback(settings: Settings) -> None:
    provider = FakeProvider(ADA)
    app = _app(settings, provider)
    app.state.session_cookie = type(app.state.session_cookie)(secure=True)
    client = browser(app)
    start = client.get("/auth/google")
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["redirect_uri"] == ["https://testserver/auth/google/callback"]
