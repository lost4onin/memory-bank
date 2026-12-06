from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import User
from memory_bank.images.photos import Photos
from memory_bank.images.storage import DATABASE
from memory_bank.images.store import DatabaseImageStore
from memory_bank.today import TodayService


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


def todays_assignment(db: Session, user: User, at: datetime) -> int:
    """The id an answer form carries: the assignment of the user's day at `at`."""
    today = TodayService(db, user, at).get()
    assert today is not None
    return today.assignment_id
