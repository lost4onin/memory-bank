"""Contract every `ImageStore` adapter passes. A new backend joins the parameter list."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from memory_bank.db.models import StoredImage, User
from memory_bank.images.blob import BlobImageStore
from memory_bank.images.store import DatabaseImageStore, ImageStore
from tests.fakes import BLOB_TOKEN, FakeBlobService

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
ADAPTERS: list[Callable[[Session], ImageStore]] = [
    DatabaseImageStore,
    lambda _db: BlobImageStore(BLOB_TOKEN, FakeBlobService().request),
]


def _user(db: Session, name: str) -> uuid.UUID:
    user = User(
        id=uuid.uuid4(), provider="dev", provider_user_id=name, display_name=name, created_at=NOW
    )
    db.add(user)
    db.flush()
    return user.id


@pytest.fixture(params=ADAPTERS)
def store(request: pytest.FixtureRequest, db: Session) -> ImageStore:
    adapter: Callable[[Session], ImageStore] = request.param
    return adapter(db)


def _put(store: ImageStore, user_id: uuid.UUID, data: bytes) -> str:
    ref = store.put(user_id, data, NOW)
    assert isinstance(ref, str)
    return ref


def test_a_photo_comes_back_byte_for_byte(db: Session, store: ImageStore) -> None:
    ada = _user(db, "ada")
    ref = _put(store, ada, b"\x01sealed bytes")
    db.flush()
    assert store.get(ada, ref) == b"\x01sealed bytes"


def test_another_user_cannot_read_or_delete_it(db: Session, store: ImageStore) -> None:
    ada, bob = _user(db, "ada"), _user(db, "bob")
    ref = _put(store, ada, b"ada's")
    db.flush()
    assert store.get(bob, ref) is None
    store.delete(bob, ref)
    assert store.get(ada, ref) == b"ada's"


def test_a_deleted_photo_is_gone(db: Session, store: ImageStore) -> None:
    ada = _user(db, "ada")
    ref = _put(store, ada, b"x")
    db.flush()
    store.delete(ada, ref)
    assert store.get(ada, ref) is None


@pytest.mark.parametrize("ref", ["", "not-a-ref", str(uuid.uuid4())])
def test_unknown_references_are_simply_missing(db: Session, store: ImageStore, ref: str) -> None:
    ada = _user(db, "ada")
    assert store.get(ada, ref) is None
    store.delete(ada, ref)


def test_photos_go_with_their_owner(db: Session) -> None:
    ada = _user(db, "ada")
    ref = DatabaseImageStore(db).put(ada, b"x", NOW)
    db.flush()
    db.execute(delete(User).where(User.id == ada))
    assert db.get(StoredImage, uuid.UUID(ref)) is None
