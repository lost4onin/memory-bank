"""Photos the database let go of leave the image store through the trash, even if it naps."""

import dataclasses
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from memory_bank.account import delete_account
from memory_bank.answers import AnswerService, Saved, SaveError
from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import Question, QuestionSource, QuestionStatus, TrashedImage, User
from memory_bank.images.blob import BlobImageStore
from memory_bank.images.photos import Photos
from memory_bank.images.storage import BLOB, UsageLedger
from memory_bank.images.trash import BATCH, empty_trash
from memory_bank.questions.tones import Tone
from memory_bank.today import TodayService
from tests.fakes import BLOB_TOKEN, FakeBlobService, todays_assignment

NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)
CIPHER = EnvelopeCipher({1: bytes(32)}, current_key_id=1)


@pytest.fixture
def ada(db: Session) -> User:
    db.add(
        Question(
            text="Show me your window?",
            tone=Tone.SINCERE,
            source=QuestionSource.SEED,
            status=QuestionStatus.ACTIVE,
            created_at=NOW - timedelta(days=400),
        )
    )
    user = User(
        id=uuid.uuid4(),
        provider="dev",
        provider_user_id="ada",
        display_name="Ada",
        created_at=NOW - timedelta(days=400),
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def blob() -> tuple[FakeBlobService, BlobImageStore]:
    service = FakeBlobService()
    return service, BlobImageStore(BLOB_TOKEN, service.request)


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (300, 200), "plum").save(out, "PNG")
    return out.getvalue()


def _save(db: Session, user: User, store: BlobImageStore, at: datetime) -> object:
    service = AnswerService(db, user, at, CIPHER, Photos(db, store, BLOB, CIPHER))
    return service.save("", uuid.uuid4(), todays_assignment(db, user, at), _png())


def _trashed(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(TrashedImage)) or 0


def test_a_deleted_account_leaves_no_blob_behind(
    db: Session, ada: User, blob: tuple[FakeBlobService, BlobImageStore]
) -> None:
    service, store = blob
    for days in (2, 1):
        assert isinstance(_save(db, ada, store, NOW - timedelta(days=days)), Saved)
    assert len(service.blobs) == 2
    delete_account(db, UsageLedger(db, BLOB), ada.id, NOW)
    assert _trashed(db) == 2
    service.down = True
    assert empty_trash(lambda _db: store)(db, NOW) == "deleted=0 held=2"
    service.down = False
    assert empty_trash(lambda _db: store)(db, NOW) == "deleted=2 held=0"
    assert service.blobs == {}
    assert _trashed(db) == 0


def test_a_save_that_loses_the_race_throws_its_upload_away(
    db: Session,
    ada: User,
    blob: tuple[FakeBlobService, BlobImageStore],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, store = blob
    assert isinstance(_save(db, ada, store, NOW), Saved)
    answered = TodayService.get

    def stale(self: TodayService) -> object:  # what a parallel request saw a moment earlier
        today = answered(self)
        return None if today is None else dataclasses.replace(today, kept_until=None)

    monkeypatch.setattr(TodayService, "get", stale)
    assert _save(db, ada, store, NOW) is SaveError.ALREADY_DONE
    assert len(service.blobs) == 2
    assert UsageLedger(db, BLOB).of_user(ada.id).count == 1
    assert empty_trash(lambda _db: store)(db, NOW) == "deleted=1 held=0"
    assert len(service.blobs) == 1


def test_a_run_takes_one_batch_and_leaves_the_rest_for_tomorrow(
    db: Session, ada: User, blob: tuple[FakeBlobService, BlobImageStore]
) -> None:
    _, store = blob
    db.add_all(
        TrashedImage(owner_id=ada.id, ref=f"photos/{ada.id}/{n:032x}", queued_at=NOW)
        for n in range(BATCH + 3)
    )
    db.flush()
    assert empty_trash(lambda _db: store)(db, NOW) == f"deleted={BATCH} held=0"
    assert _trashed(db) == 3
