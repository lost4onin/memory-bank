import base64
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from memory_bank.db.models import LinkedIdentity, PushSubscription, User
from memory_bank.main import create_app
from memory_bank.push.keys import generate
from memory_bank.push.subscriptions import REMINDER_TIME_UTC
from memory_bank.settings import Settings
from tests.web import signed_in

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc123"
P256DH = base64.urlsafe_b64encode(b"\x04" + bytes(64)).rstrip(b"=").decode()
AUTH = base64.urlsafe_b64encode(bytes(range(16))).rstrip(b"=").decode()


def _body(endpoint: str = ENDPOINT, p256dh: str = P256DH, auth: str = AUTH) -> dict[str, object]:
    return {"endpoint": endpoint, "expirationTime": None, "keys": {"p256dh": p256dh, "auth": auth}}


@pytest.fixture
def push_settings(settings: Settings) -> Settings:
    keys = generate()
    return settings.model_copy(
        update={
            "vapid_public_key": keys.public,
            "vapid_private_key": SecretStr(keys.private),
            "vapid_subject": "https://cherish.example",
        }
    )


@pytest.fixture
def client(push_settings: Settings, engine: Engine) -> TestClient:
    return signed_in(create_app(push_settings))


def _rows(db: Session) -> list[PushSubscription]:
    db.expire_all()
    return list(db.scalars(select(PushSubscription)))


def _enabled(db: Session, name: str) -> bool:
    db.expire_all()
    return (
        db.scalars(select(User).join(LinkedIdentity).where(LinkedIdentity.subject == name))
        .one()
        .push_enabled
    )


def test_subscribing_keeps_the_keys_sealed(client: TestClient, db: Session) -> None:
    assert client.post("/api/push/subscription", json=_body()).status_code == 204
    (row,) = _rows(db)
    assert row.endpoint == ENDPOINT
    assert AUTH.encode() not in row.keys_ciphertext
    assert _enabled(db, "ada")


def test_subscribing_again_from_the_same_browser_keeps_one_row(
    client: TestClient, db: Session
) -> None:
    client.post("/api/push/subscription", json=_body())
    client.post("/api/push/subscription", json=_body())
    assert len(_rows(db)) == 1


def test_letting_go_removes_only_your_own_row(
    push_settings: Settings, client: TestClient, db: Session
) -> None:
    bob = signed_in(create_app(push_settings), "bob")
    client.post("/api/push/subscription", json=_body())
    bob.post("/api/push/subscription", json=_body())
    response = client.request("DELETE", "/api/push/subscription", json={"endpoint": ENDPOINT})
    assert response.status_code == 204
    assert len(_rows(db)) == 1
    assert not _enabled(db, "ada")
    assert _enabled(db, "bob")


@pytest.mark.parametrize(
    "body",
    [
        _body(endpoint="http://fcm.googleapis.com/fcm/send/abc"),
        _body(endpoint="https://169.254.169.254/latest/meta-data"),
        _body(endpoint="https://fcm.googleapis.com.evil.test/x"),
        _body(endpoint="https://fcm.googleapis.com:8443/x"),
        _body(endpoint="https://user@fcm.googleapis.com/x"),
        _body(endpoint="https://fcm.googleapis.com/" + "x" * 1000),
        _body(p256dh=AUTH),
        _body(auth=P256DH),
        _body(auth="not base64!"),
    ],
)
def test_only_real_push_services_and_proper_keys_get_in(
    client: TestClient, db: Session, body: dict[str, object]
) -> None:
    assert client.post("/api/push/subscription", json=body).status_code == 422
    assert _rows(db) == []


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://updates.push.services.mozilla.com/wpush/v2/x",
        "https://web.push.apple.com/QX",
        "https://api.push.apple.com/3/device/x",
        "https://wns2-par02p.notify.windows.com/w/?token=x",
    ],
)
def test_the_big_browsers_push_services_are_welcome(client: TestClient, endpoint: str) -> None:
    assert client.post("/api/push/subscription", json=_body(endpoint)).status_code == 204


def test_settings_offers_the_switch_with_the_public_key(
    push_settings: Settings, client: TestClient
) -> None:
    page = client.get("/settings").text
    assert f'data-key="{push_settings.vapid_public_key}"' in page
    assert 'data-elsewhere="no"' in page
    assert "/static/reminders.mjs" in page
    assert "Add to Home Screen" in page
    client.post("/api/push/subscription", json=_body())
    assert 'data-elsewhere="yes"' in client.get("/settings").text


def test_without_keys_reminders_stay_off(settings: Settings, engine: Engine, db: Session) -> None:
    client = signed_in(create_app(settings))
    assert "Reminders are not switched on" in client.get("/settings").text
    assert client.post("/api/push/subscription", json=_body()).status_code == 503
    assert _rows(db) == []


def test_the_service_worker_is_served_from_the_root_uncached(client: TestClient) -> None:
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers["cache-control"] == "no-cache"
    assert "notificationclick" in response.text


def test_the_cron_fires_at_the_reminder_time() -> None:
    (cron,) = json.loads((ROOT / "vercel.json").read_text())["crons"]
    minute, hour = re.split(r"\s+", cron["schedule"])[:2]
    assert (int(hour), int(minute)) == (REMINDER_TIME_UTC.hour, REMINDER_TIME_UTC.minute)


def test_vapid_keys_come_as_a_pair() -> None:
    with pytest.raises(ValidationError, match="set together"):
        Settings(_env_file=None, vapid_public_key="abc")  # type: ignore[call-arg]
    blank = Settings(  # type: ignore[call-arg]
        _env_file=None, vapid_public_key="", vapid_private_key=SecretStr("")
    )
    assert blank.vapid_public_key is None
    assert blank.vapid_private_key is None
