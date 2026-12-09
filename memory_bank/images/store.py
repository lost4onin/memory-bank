"""Where photos live. Callers hand over bytes that are already encrypted and get back a
reference; every read and delete names the owner, so one user can never reach another's photo.
A backend that does not answer says so with `StoreUnavailable` instead of raising."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sqlalchemy.orm import Session

from memory_bank.db.models import StoredImage
from memory_bank.db.scoped import UserScopedRepository


@dataclass(frozen=True)
class StoreUnavailable:
    """Nothing was stored, read or deleted; the same call may work later."""


class ImageStore(Protocol):
    def put(self, user_id: uuid.UUID, data: bytes, now: datetime) -> str | StoreUnavailable: ...

    def get(self, user_id: uuid.UUID, ref: str) -> bytes | StoreUnavailable | None: ...

    def delete(self, user_id: uuid.UUID, ref: str) -> StoreUnavailable | None: ...


def _uuid(ref: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(ref)
    except ValueError:
        return None


class DatabaseImageStore:
    """Photos as rows in the `images` table, inside the caller's transaction."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def put(self, user_id: uuid.UUID, data: bytes, now: datetime) -> str:
        row = StoredImage(id=uuid.uuid4(), user_id=user_id, data=data, created_at=now)
        self._db.add(row)
        return str(row.id)

    def get(self, user_id: uuid.UUID, ref: str) -> bytes | None:
        image_id = _uuid(ref)
        row = None if image_id is None else _Images(self._db, user_id).get(image_id)
        return None if row is None else row.data

    def delete(self, user_id: uuid.UUID, ref: str) -> None:
        image_id = _uuid(ref)
        if image_id is not None:
            _Images(self._db, user_id).delete(image_id)


class _Images(UserScopedRepository[StoredImage]):
    model = StoredImage
