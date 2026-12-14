from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from memory_bank.db.models import User
from memory_bank.main import create_app
from memory_bank.questions.tones import ToneSetting
from memory_bank.settings import Settings
from tests.web import browser, signed_in


def _tone(db: Session) -> ToneSetting | None:
    db.expire_all()
    return db.scalar(select(User.tone_setting))


def test_the_dial_starts_on_mixed(settings: Settings, engine: Engine) -> None:
    page = signed_in(create_app(settings)).get("/settings").text
    assert 'value="mixed" checked' in page


def test_turning_the_dial_is_saved(settings: Settings, engine: Engine, db: Session) -> None:
    client = signed_in(create_app(settings))
    response = client.post("/settings/tone", data={"tone": "unsettling"})
    assert response.headers["location"] == "/settings?saved=1"
    assert _tone(db) is ToneSetting.UNSETTLING
    assert 'role="status">Saved.' in client.get("/settings?saved=1").text


def test_the_gentle_shortcut_goes_back_to_today(
    settings: Settings, engine: Engine, db: Session
) -> None:
    client = signed_in(create_app(settings))
    assert "Switch to gentle questions" in client.get("/today").text
    response = client.post("/settings/tone", data={"tone": "gentle", "back": "today"})
    assert response.headers["location"] == "/today"
    assert _tone(db) is ToneSetting.GENTLE
    assert "Switch to gentle questions" not in client.get("/today").text


def test_an_unknown_tone_is_refused(settings: Settings, engine: Engine) -> None:
    client = signed_in(create_app(settings))
    assert client.post("/settings/tone", data={"tone": "chaotic"}).status_code == 422


def test_the_privacy_page_is_public_and_honest(settings: Settings, engine: Engine) -> None:
    page = browser(create_app(settings)).get("/privacy").text
    assert "not end-to-end" in page
    assert "366 days" in page
    assert "kept in this browser, unencrypted" in page


def test_the_photo_meter_starts_empty(settings: Settings, engine: Engine) -> None:
    page = signed_in(create_app(settings)).get("/settings").text
    assert "Photos: 0.0 MB of 8 MB" in page
    assert '<rect width="0%"' in page
    assert "paused" not in page
