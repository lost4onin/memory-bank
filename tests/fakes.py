from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.images.photos import Photos
from memory_bank.images.storage import DATABASE
from memory_bank.images.store import DatabaseImageStore


class FakeClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


def photos_for(db: Session, cipher: EnvelopeCipher) -> Photos:
    """The real photo path over the database store, as the app wires it."""
    return Photos(db, DatabaseImageStore(db), DATABASE, cipher)
