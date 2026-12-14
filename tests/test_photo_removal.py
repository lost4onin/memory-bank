"""Deleting an old photo: the space comes back, the words and the day stay."""

import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.answers import AnswerService, Saved, remove_photo
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import (
    Answer,
    AnswerKind,
    Question,
    QuestionSource,
    QuestionStatus,
    StoredImage,
    User,
)
from memory_bank.images.blob import BlobImageStore
from memory_bank.images.photos import Photos
from memory_bank.images.storage import BLOB, DATABASE, Usage, UsageLedger
from memory_bank.images.store import StoreUnavailable
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.fakes import BLOB_TOKEN, FakeBlobService, todays_assignment
from tests.web import answer_fields, signed_in

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(32)}, current_key_id=1)


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "plum").save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def question(db: Session) -> None:
    db.add(
        Question(
            text="Show me your window?",
            tone=Tone.SINCERE,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=NOW - timedelta(days=400),
        )
    )
    db.commit()


@pytest.fixture
def client(settings: Settings, engine: Engine, question: None) -> TestClient:
    return signed_in(create_app(settings))


def _answer_with_photo(client: TestClient, db: Session, text: str) -> str:
    client.post(
        "/answer",
        data={"text": text, **answer_fields(client.get("/answer").text)},
        files={"photo": ("window.png", _png(), "image/png")},
    )
    return f"/archive/{db.scalars(select(Answer.id)).one()}"


def test_the_photo_goes_and_the_words_stay(client: TestClient, db: Session) -> None:
    entry = _answer_with_photo(client, db, "Rain again")
    assert "Your words stay." in client.get(entry).text
    response = client.post(f"{entry}/photo/delete")
    assert (response.status_code, response.headers["location"]) == (303, entry)
    page = client.get(entry).text
    assert "Rain again" in page
    assert "/photo" not in page
    assert client.get(f"{entry}/photo").status_code == 404
    answer = db.scalars(select(Answer)).one()
    assert answer.kind is AnswerKind.TEXT
    assert db.scalar(select(func.count()).select_from(StoredImage)) == 0
    ledger = UsageLedger(db, DATABASE)
    assert ledger.of_user(answer.user_id) == ledger.overall() == Usage(0, 0)


def test_a_day_that_was_only_a_photo_still_counts(client: TestClient, db: Session) -> None:
    entry = _answer_with_photo(client, db, "")
    assert "still counts as answered" in client.get(entry).text
    client.post(f"{entry}/photo/delete")
    assert "You deleted the photo for this day." in client.get(entry).text
    assert "A photo, since deleted" in client.get("/archive").text
    assert "Answered. Kept until" in client.get("/today").text


def test_a_second_tap_frees_nothing_twice(client: TestClient, db: Session) -> None:
    entry = _answer_with_photo(client, db, "Rain again")
    for _ in range(2):
        assert client.post(f"{entry}/photo/delete").status_code == 303
    assert UsageLedger(db, DATABASE).overall() == Usage(0, 0)


def test_nobody_deletes_someone_elses_photo(
    client: TestClient, settings: Settings, db: Session
) -> None:
    entry = _answer_with_photo(client, db, "Rain again")
    bob = signed_in(create_app(settings), "bob")
    assert bob.post(f"{entry}/photo/delete").status_code == 404
    assert client.get(f"{entry}/photo").status_code == 200


def test_a_store_that_does_not_answer_keeps_the_photo(db: Session, question: None) -> None:
    ada = User(id=uuid.uuid4(), display_name="Ada", created_at=NOW)
    db.add(ada)
    db.flush()
    service = FakeBlobService()
    photos = Photos(db, BlobImageStore(BLOB_TOKEN, service.request), BLOB, CIPHER)
    saved = AnswerService(db, ada, NOW, CIPHER, photos).save(
        "", uuid.uuid4(), todays_assignment(db, ada, NOW), _png()
    )
    assert isinstance(saved, Saved)
    service.down = True
    refused = remove_photo(db, ada.id, saved.answer_id, photos, NOW)
    assert isinstance(refused, StoreUnavailable)
    assert UsageLedger(db, BLOB).of_user(ada.id).count == 1
    service.down = False
    assert remove_photo(db, ada.id, saved.answer_id, photos, NOW) is None
    assert service.blobs == {}
    assert UsageLedger(db, BLOB).of_user(ada.id) == Usage(0, 0)


def test_the_page_says_when_the_store_did_not_answer(
    settings: Settings, engine: Engine, question: None, db: Session
) -> None:
    app = create_app(settings)
    service = FakeBlobService()
    store = BlobImageStore(BLOB_TOKEN, service.request)
    app.state.image_store = lambda _db: store
    client = signed_in(app)
    entry = _answer_with_photo(client, db, "Rain again")
    service.down = True
    response = client.post(f"{entry}/photo/delete")
    assert response.status_code == 503
    assert "the photo is still here" in response.text
    assert "Rain again" in response.text
