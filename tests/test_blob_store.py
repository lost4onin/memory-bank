"""The Vercel Blob adapter on the wire, and what the app does when the store does not answer.
The shared behaviour is in the `ImageStore` contract (test_image_store.py)."""

import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr, ValidationError
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from memory_bank.answers import AnswerService, Saved
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.engine import make_session_factory
from memory_bank.db.models import Answer, Question, QuestionSource, QuestionStatus, User
from memory_bank.images.blob import TIMEOUT_SECONDS, BlobImageStore
from memory_bank.images.photos import Photos
from memory_bank.images.storage import BLOB, DATABASE, UsageLedger
from memory_bank.images.store import StoreUnavailable
from memory_bank.jobs import purge_expired_answers, purge_expired_photos, run_daily
from memory_bank.main import create_app
from memory_bank.questions.tones import Tone
from memory_bank.settings import Settings
from tests.fakes import BLOB_TOKEN, FakeBlobService, todays_assignment
from tests.web import answer_fields, signed_in

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(32)}, current_key_id=1)
ADA = uuid.UUID("00000000-0000-4000-8000-00000000000a")


@pytest.fixture
def questions(db: Session) -> None:
    for n in range(3):
        db.add(
            Question(
                text=f"Question {n}?",
                tone=Tone.SINCERE,
                source=QuestionSource.SEED,
                status=QuestionStatus.ACTIVE,
                created_at=NOW - timedelta(days=500),
            )
        )
    db.commit()


@pytest.fixture
def ada(db: Session, questions: None) -> User:
    user = User(
        id=ADA,
        provider="dev",
        provider_user_id="ada",
        display_name="Ada",
        created_at=NOW - timedelta(days=500),
    )
    db.add(user)
    db.flush()
    return user


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "plum").save(out, "PNG")
    return out.getvalue()


def test_uploads_are_private_never_overwrite_and_carry_the_store() -> None:
    service = FakeBlobService()
    ref = BlobImageStore(BLOB_TOKEN, service.request).put(ADA, b"sealed", NOW)
    assert isinstance(ref, str)
    assert ref.startswith(f"photos/{ADA}/")
    method, url, headers = service.calls[0]
    assert (method, url) == ("PUT", "https://vercel.com/api/blob/")
    assert headers["x-vercel-blob-access"] == "private"
    assert headers["x-allow-overwrite"] == "0"
    assert headers["x-vercel-blob-store-id"] == "abc"
    assert headers["x-api-version"] == "13"


def test_a_reference_naming_someone_else_never_leaves_the_app() -> None:
    service = FakeBlobService()
    store = BlobImageStore(BLOB_TOKEN, service.request)
    bob = uuid.uuid4()
    assert store.get(bob, f"photos/{ADA}/{'a' * 32}") is None
    assert store.delete(bob, f"photos/{ADA}/{'a' * 32}") is None
    assert store.get(ADA, f"photos/{ADA}/../{'a' * 32}") is None
    assert service.calls == []


def test_every_call_has_a_timeout() -> None:
    seen: list[object] = []

    def request(method: str, url: str, **kwargs: Any) -> requests.Response:
        seen.append(kwargs["timeout"])
        raise requests.Timeout

    store = BlobImageStore(BLOB_TOKEN, request)
    assert store.put(ADA, b"x", NOW) == StoreUnavailable()
    assert store.get(ADA, f"photos/{ADA}/{'a' * 32}") == StoreUnavailable()
    assert store.delete(ADA, f"photos/{ADA}/{'a' * 32}") == StoreUnavailable()
    assert seen == [TIMEOUT_SECONDS] * 3


def test_a_store_that_errors_is_unavailable_but_a_missing_blob_is_just_missing() -> None:
    service = FakeBlobService()
    store = BlobImageStore(BLOB_TOKEN, service.request)
    assert store.get(ADA, f"photos/{ADA}/{'b' * 32}") is None
    service.down = True
    assert store.put(ADA, b"x", NOW) == StoreUnavailable()


@pytest.mark.parametrize("token", ["", "vercel_blob_rw_", "sk_live_abc", "vercel_blob_rw_a-b_c"])
def test_only_a_read_write_token_is_accepted(token: str) -> None:
    with pytest.raises(ValueError, match="token"):
        BlobImageStore(token)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, blob_read_write_token=token or "x")  # type: ignore[call-arg, arg-type]


def test_with_a_token_the_app_keeps_full_size_photos_in_blob(settings: Settings) -> None:
    app = create_app(settings.model_copy(update={"blob_read_write_token": SecretStr(BLOB_TOKEN)}))
    assert app.state.storage_plan is BLOB
    assert isinstance(app.state.image_store(None), BlobImageStore)
    assert create_app(settings).state.storage_plan is DATABASE


def _store() -> tuple[FakeBlobService, BlobImageStore]:
    service = FakeBlobService()
    return service, BlobImageStore(BLOB_TOKEN, service.request)


def test_an_upload_that_fails_saves_nothing_and_charges_nothing(db: Session, ada: User) -> None:
    service, store = _store()
    service.down = True
    answers = AnswerService(db, ada, NOW, CIPHER, Photos(db, store, BLOB, CIPHER))
    outcome = answers.save("words", uuid.uuid4(), todays_assignment(db, ada, NOW), _png())
    assert outcome == StoreUnavailable()
    assert db.scalar(select(func.count()).select_from(Answer)) == 0
    assert UsageLedger(db, BLOB).of_user(ADA).count == 0


@pytest.fixture
def down_client(
    settings: Settings, engine: Engine, questions: None
) -> tuple[TestClient, FakeBlobService]:
    service, store = _store()
    app = create_app(settings)
    app.state.storage_plan = BLOB
    app.state.image_store = lambda _db: store
    return signed_in(app), service


def test_the_page_and_the_api_say_try_again(
    down_client: tuple[TestClient, FakeBlobService],
) -> None:
    client, service = down_client
    service.down = True
    fields = answer_fields(client.get("/answer").text)
    files = {"photo": ("cat.png", _png(), "image/png")}
    page = client.post("/answer", data={"text": "Biscuit", **fields}, files=files)
    assert page.status_code == 503
    assert "did not answer" in page.text
    assert "Biscuit</textarea>" in page.text
    api = client.post("/api/answers", data={"text": "Biscuit", **fields}, files=files)
    assert api.status_code == 503  # the page script keeps it in the outbox
    assert api.json()["error"]["kind"] == "unavailable"


def test_a_photo_out_of_reach_is_503_not_404_and_so_is_the_export(
    down_client: tuple[TestClient, FakeBlobService], db: Session
) -> None:
    client, service = down_client
    fields = answer_fields(client.get("/answer").text)
    files = {"photo": ("cat.png", _png(), "image/png")}
    assert client.post("/answer", data=fields, files=files).status_code == 303
    answer_id = db.scalars(select(Answer.id)).one()
    assert client.get(f"/archive/{answer_id}/photo").status_code == 200
    service.down = True
    assert client.get(f"/archive/{answer_id}/photo").status_code == 503
    assert client.get("/settings/export").status_code == 503


def test_an_expired_photo_the_store_cannot_reach_waits_with_its_answer(
    engine: Engine, db: Session, ada: User
) -> None:
    then = NOW - timedelta(days=366)
    service, store = _store()
    photos = Photos(db, store, BLOB, CIPHER)
    saved = AnswerService(db, ada, then, CIPHER, photos).save(
        "", uuid.uuid4(), todays_assignment(db, ada, then), _png()
    )
    assert isinstance(saved, Saved)
    db.commit()
    service.down = True
    steps = {
        "purge_photos": purge_expired_photos(lambda _db: store, BLOB),
        "purge_answers": purge_expired_answers,
    }
    results = run_daily(make_session_factory(engine), NOW, steps)
    assert [r.detail for r in results] == ["photos=0 held=1", "answers=0 days=0"]
    service.down = False
    results = run_daily(make_session_factory(engine), NOW + timedelta(days=1), steps)
    assert results[0].detail == "photos=1 held=0"
    assert service.blobs == {}
    db.expire_all()
    assert UsageLedger(db, BLOB).of_user(ADA).count == 0
