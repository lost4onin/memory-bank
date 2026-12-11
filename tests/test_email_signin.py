import re

import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient

from memory_bank.auth.mail import Mail, SendFailed
from memory_bank.auth.passwords import Passwords
from memory_bank.main import create_app
from memory_bank.settings import Settings
from tests.web import browser

ADA = {"name": "Ada", "email": "ada@example.com", "password": "correct horse battery"}


class FakeSender:
    def __init__(self, fails: bool = False) -> None:
        self.sent: list[Mail] = []
        self.fails = fails

    def send(self, mail: Mail) -> SendFailed | None:
        if self.fails:
            return SendFailed("down")
        self.sent.append(mail)
        return None


def _app(settings: Settings, sender: FakeSender) -> FastAPI:
    app = create_app(settings)
    hasher = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    app.state.passwords = Passwords(hasher, app.state.email_index)
    app.state.email_sender = sender
    app.state.public_url = "https://cherish.test"
    return app


def _token(mail: Mail) -> str:
    found = re.search(r"https://cherish\.test/auth/email/link\?token=(\S+)", mail.text)
    assert found is not None
    return found.group(1)


@pytest.mark.usefixtures("engine")
def test_the_door_stays_shut_without_a_sender(settings: Settings) -> None:
    client = browser(create_app(settings))
    assert "/auth/email/new" not in client.get("/").text
    assert client.get("/auth/email/new").status_code == 404
    assert client.post("/auth/email/new", data=ADA).status_code == 404


@pytest.mark.usefixtures("engine")
def test_sign_up_mails_a_link_that_opens_the_account(settings: Settings) -> None:
    sender = FakeSender()
    client = browser(_app(settings, sender))
    assert "/auth/email/new" in client.get("/").text
    sent = client.post("/auth/email/new", data=ADA)
    assert sent.status_code == 200
    assert "Check your inbox" in sent.text
    (mail,) = sender.sent
    assert mail.to == "ada@example.com"
    token = _token(mail)
    landing = client.get(f"/auth/email/link?token={token}")
    assert landing.status_code == 200
    assert 'action="/auth/email/link"' in landing.text
    opened = client.post("/auth/email/link", data={"token": token})
    assert opened.status_code == 303
    assert opened.headers["location"] == "/today"
    assert client.get("/today").status_code == 200
    again = browser(client.app).post("/auth/email/link", data={"token": token})  # type: ignore[arg-type]
    assert again.status_code == 410
    assert "run out" in again.text


@pytest.mark.usefixtures("engine")
def test_an_address_with_a_password_gets_a_mail_not_a_tell(settings: Settings) -> None:
    sender = FakeSender()
    client = browser(_app(settings, sender))
    client.post("/auth/email/new", data=ADA)
    client.post("/auth/email/link", data={"token": _token(sender.sent[0])})
    page = browser(client.app).post("/auth/email/new", data=ADA)  # type: ignore[arg-type]
    assert page.status_code == 200
    assert "Check your inbox" in page.text
    assert sender.sent[-1].subject == "You already have a Cherish it password"
    assert "token=" not in sender.sent[-1].text


@pytest.mark.usefixtures("engine")
@pytest.mark.parametrize(
    ("field", "value"),
    [("email", "not-an-address"), ("password", "short"), ("name", "  "), ("password", "x" * 129)],
)
def test_bad_fields_come_back_with_a_reason_and_send_nothing(
    settings: Settings, field: str, value: str
) -> None:
    sender = FakeSender()
    page = browser(_app(settings, sender)).post("/auth/email/new", data=ADA | {field: value})
    assert page.status_code == 422
    assert 'role="alert"' in page.text
    assert sender.sent == []
    assert "correct horse" not in page.text


@pytest.mark.usefixtures("engine")
def test_one_address_gets_at_most_three_mails_an_hour(settings: Settings) -> None:
    sender = FakeSender()
    client = browser(_app(settings, sender))
    for _ in range(5):
        assert "Check your inbox" in client.post("/auth/email/new", data=ADA).text
    assert len(sender.sent) == 3


@pytest.mark.usefixtures("engine")
def test_a_mail_that_does_not_go_out_says_so(settings: Settings) -> None:
    page = browser(_app(settings, FakeSender(fails=True))).post("/auth/email/new", data=ADA)
    assert page.status_code == 422
    assert "did not go out" in page.text


def _opened(settings: Settings) -> TestClient:
    sender = FakeSender()
    client = browser(_app(settings, sender))
    client.post("/auth/email/new", data=ADA)
    client.post("/auth/email/link", data={"token": _token(sender.sent[0])})
    return browser(client.app)  # type: ignore[arg-type]


@pytest.mark.usefixtures("engine")
def test_the_landing_form_signs_in_with_the_password(settings: Settings) -> None:
    client = _opened(settings)
    assert 'action="/auth/email/signin"' in client.get("/").text
    login = {"email": "ada@example.com", "password": ADA["password"]}
    signed = client.post("/auth/email/signin", data=login)
    assert signed.status_code == 303
    assert signed.headers["location"] == "/today"
    assert client.get("/today").status_code == 200


@pytest.mark.usefixtures("engine")
def test_a_wrong_password_goes_back_with_the_same_notice(settings: Settings) -> None:
    client = _opened(settings)
    for email in ("ada@example.com", "nobody@example.com"):
        miss = client.post("/auth/email/signin", data={"email": email, "password": "wrong guess!"})
        assert miss.status_code == 303
        assert miss.headers["location"] == "/?signin=failed#sign-in"
    assert client.get("/today").status_code != 200


@pytest.mark.usefixtures("engine")
def test_ten_guesses_an_hour_then_even_the_right_password_waits(settings: Settings) -> None:
    client = _opened(settings)
    for _ in range(10):
        client.post("/auth/email/signin", data={"email": "ada@example.com", "password": "nope!"})
    right = client.post(
        "/auth/email/signin", data={"email": "ada@example.com", "password": ADA["password"]}
    )
    assert right.headers["location"] == "/?signin=failed#sign-in"


def _reset_token(mail: Mail) -> str:
    found = re.search(r"https://cherish\.test/auth/email/reset/link\?token=(\S+)", mail.text)
    assert found is not None
    return found.group(1)


@pytest.mark.usefixtures("engine")
def test_a_reset_mail_leads_to_a_new_password(settings: Settings) -> None:
    sender = FakeSender()
    client = browser(_app(settings, sender))
    client.post("/auth/email/new", data=ADA)
    client.post("/auth/email/link", data={"token": _token(sender.sent[0])})
    assert client.get("/today").status_code == 200
    stranger = browser(client.app)  # type: ignore[arg-type]
    asked = stranger.post("/auth/email/reset", data={"email": "ada@example.com"})
    assert asked.status_code == 200
    assert "Check your inbox" in asked.text
    token = _reset_token(sender.sent[-1])
    assert 'name="token"' in stranger.get(f"/auth/email/reset/link?token={token}").text
    short = stranger.post("/auth/email/reset/link", data={"token": token, "password": "tiny"})
    assert short.status_code == 422
    done = stranger.post(
        "/auth/email/reset/link", data={"token": token, "password": "a brand new password"}
    )
    assert done.status_code == 303
    assert done.headers["location"] == "/today"
    assert stranger.get("/today").status_code == 200
    assert client.get("/today").status_code != 200  # the older session is gone
    used = stranger.post("/auth/email/reset/link", data={"token": token, "password": "x" * 20})
    assert used.status_code == 410
    assert "run out" in used.text


@pytest.mark.usefixtures("engine")
def test_a_reset_for_an_unknown_address_looks_the_same_and_mails_no_link(
    settings: Settings,
) -> None:
    sender = FakeSender()
    page = browser(_app(settings, sender)).post("/auth/email/reset", data={"email": "eve@x.test"})
    assert page.status_code == 200
    assert "Check your inbox" in page.text
    assert sender.sent[-1].subject == "No Cherish it password here"
    assert "token=" not in sender.sent[-1].text
