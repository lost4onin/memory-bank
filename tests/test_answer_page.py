import io
import re
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.db.models import (
    Answer,
    AnswerKind,
    Question,
    QuestionSource,
    QuestionStatus,
    User,
)
from memory_bank.images.storage import DATABASE, UsageLedger
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.web import signed_in

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


@pytest.fixture
def client(settings: Settings, engine: Engine, db: Session) -> TestClient:
    db.add(
        Question(
            text="What was your cat called?",
            tone=Tone.FUNNY,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
    )
    db.commit()
    return signed_in(create_app(settings))


def _key(page: str) -> str:
    match = re.search(r'name="client_key" value="([0-9a-f-]{36})"', page)
    assert match is not None
    return match.group(1)


def test_answer_then_today_says_how_long_it_is_kept(client: TestClient, db: Session) -> None:
    page = client.get("/answer").text
    assert "What was your cat called?" in page
    response = client.post("/answer", data={"text": "Biscuit", "client_key": _key(page)})
    assert response.status_code == 303
    assert "Kept until" in client.get("/today").text
    assert client.get("/answer").headers["location"] == "/today"


def test_pressing_save_twice_keeps_one_answer(client: TestClient, db: Session) -> None:
    form = {"text": "Biscuit", "client_key": _key(client.get("/answer").text)}
    assert client.post("/answer", data=form).status_code == 303
    assert client.post("/answer", data=form).status_code == 303
    assert db.scalar(select(func.count()).select_from(Answer)) == 1


def test_an_empty_answer_comes_back_with_a_message(client: TestClient) -> None:
    response = client.post("/answer", data={"text": "   ", "client_key": str(uuid.uuid4())})
    assert response.status_code == 400
    assert "Write something or add a photo first" in response.text
    assert 'role="alert"' in response.text


def test_a_bad_client_key_is_a_validation_error(client: TestClient) -> None:
    response = client.post("/answer", data={"text": "hi", "client_key": "nope"})
    assert response.status_code == 422


def test_a_skipped_day_has_no_answer_page(client: TestClient) -> None:
    client.post("/today/skip")
    assert client.get("/answer").headers["location"] == "/today"


def test_the_database_never_sees_the_words(client: TestClient, engine: Engine) -> None:
    page = client.get("/answer").text
    client.post("/answer", data={"text": "Biscuit the brave", "client_key": _key(page)})
    with engine.connect() as connection:
        rows = connection.exec_driver_sql("SELECT text_ciphertext FROM answers").all()
    assert len(rows) == 1
    assert b"Biscuit" not in bytes(rows[0][0])


def _jpeg(colour: str = "teal", size: tuple[int, int] = (1600, 1200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG")
    return out.getvalue()


def _post_photo(client: TestClient, raw: bytes, text: str = "") -> Response:
    page = client.get("/answer").text
    return client.post(
        "/answer",
        data={"text": text, "client_key": _key(page)},
        files={"photo": ("cat.jpg", raw, "image/jpeg")},
    )


def test_a_photo_alone_is_an_answer(client: TestClient, db: Session, engine: Engine) -> None:
    assert 'enctype="multipart/form-data"' in client.get("/answer").text
    assert _post_photo(client, _jpeg()).status_code == 303
    answer = db.scalars(select(Answer)).one()
    assert answer.kind is AnswerKind.IMAGE
    assert answer.text_ciphertext is None
    with engine.connect() as connection:
        stored = bytes(connection.exec_driver_sql("SELECT data FROM images").scalar_one())
    assert b"WEBP" not in stored
    assert len(stored) <= DATABASE.photo.cap_bytes + 64
    assert UsageLedger(db, DATABASE).of_user(answer.user_id).bytes == len(stored)


def test_words_and_a_photo_together(client: TestClient, db: Session) -> None:
    assert _post_photo(client, _jpeg(), text="Biscuit").status_code == 303
    assert db.scalars(select(Answer)).one().kind is AnswerKind.BOTH


def test_a_file_that_is_not_a_photo_comes_back_with_a_message(
    client: TestClient, db: Session
) -> None:
    response = _post_photo(client, b"<svg/> renamed to .jpg", text="Biscuit")
    assert response.status_code == 400
    assert "not a JPEG, PNG or WebP" in response.text
    assert ">Biscuit</textarea>" in response.text
    assert db.scalar(select(func.count()).select_from(Answer)) == 0


def test_a_full_quota_turns_the_picker_off_but_text_still_works(
    client: TestClient, db: Session
) -> None:
    user_id = db.scalars(select(User.id)).one()
    UsageLedger(db, DATABASE).charge(user_id, DATABASE.user_quota, NOW)
    db.commit()
    page = client.get("/answer").text
    assert "8 MB of photo space is full" in page
    assert 'name="photo"' not in page
    response = _post_photo(client, _jpeg())
    assert response.status_code == 400
    assert "photo space is full" in response.text
    assert client.post("/answer", data={"text": "hi", "client_key": _key(page)}).status_code == 303


def test_uploads_pause_for_everyone_near_the_ceiling(client: TestClient, db: Session) -> None:
    user_id = db.scalars(select(User.id)).one()
    UsageLedger(db, DATABASE).charge(user_id, DATABASE.pause_at, NOW)
    db.commit()
    assert "paused for everyone" in client.get("/answer").text
    assert "paused for everyone" in _post_photo(client, _jpeg()).text


def test_the_page_shrinks_photos_with_the_plan_limits(client: TestClient) -> None:
    page = client.get("/answer").text
    assert '<script type="module" src="/static/answer.mjs"></script>' in page
    assert f'data-long-edge="{DATABASE.photo.long_edge}"' in page
    assert f'data-target-bytes="{DATABASE.photo.target_bytes}"' in page
    assert 'aria-live="polite"' in page
    assert 'data-draft-key="' in page
    assert 'id="text-count"' in page
    module = client.get("/static/compress.mjs")
    assert module.headers["content-type"].startswith("text/javascript")
