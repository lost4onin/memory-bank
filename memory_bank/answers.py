"""Saving today's answer (words, a photo or both): sealed with the owner's key, kept for
366 days, and safe to retry (the client's idempotency key finds an earlier save). An answer
names the assignment it was written for, so one sent after midnight never lands on the
next day's question."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import Answer, AnswerKind, User
from memory_bank.db.repos import Answers
from memory_bank.images.photos import Photos
from memory_bank.images.pipeline import Rejection
from memory_bank.images.storage import Refusal
from memory_bank.images.store import StoreUnavailable
from memory_bank.images.trash import throw_away
from memory_bank.today import TodayService

RETENTION = timedelta(days=366)
MAX_TEXT = 5000


class SaveError(StrEnum):
    EMPTY = "empty"
    TOO_LONG = "too_long"
    NO_QUESTION = "no_question"
    ALREADY_DONE = "already_done"
    PASSED = "passed"


@dataclass(frozen=True)
class Saved:
    answer_id: uuid.UUID
    expires_at: datetime


class AnswerService:
    def __init__(
        self, db: Session, user: User, now: datetime, cipher: EnvelopeCipher, photos: Photos
    ) -> None:
        self._db = db
        self._photos = photos
        self._user = user
        self._now = now
        self._cipher = cipher
        self._answers = Answers(db, user.id)

    def save(
        self, text: str, client_key: uuid.UUID, assignment_id: int, photo: bytes | None = None
    ) -> Saved | SaveError | Rejection | Refusal | StoreUnavailable:
        earlier = self._answers.by_client_key(client_key)
        if earlier is not None:
            return Saved(earlier.id, earlier.expires_at)
        text = text.strip()
        if not text and not photo:
            return SaveError.EMPTY
        if len(text) > MAX_TEXT:
            return SaveError.TOO_LONG
        today = TodayService(self._db, self._user, self._now).get()
        if today is None:
            return SaveError.NO_QUESTION
        if today.assignment_id != assignment_id:
            return SaveError.PASSED
        if today.answered or today.skipped:
            return SaveError.ALREADY_DONE
        sealed = self._photos.seal(self._user.id, photo) if photo else None
        if isinstance(sealed, Rejection | Refusal):
            return sealed
        answer = Answer(
            id=uuid.uuid4(),
            user_id=self._user.id,
            question_id=today.question_id,
            assignment_id=today.assignment_id,
            kind=_kind(bool(text), sealed is not None),
            text_ciphertext=self._cipher.encrypt(self._user.id, text.encode()) if text else None,
            client_key=client_key,
            created_at=self._now,
            expires_at=self._now + RETENTION,
        )
        ref: str | None = None
        try:
            with self._db.begin_nested():
                if sealed is not None:
                    kept = self._photos.keep(self._user.id, sealed, self._now)
                    if isinstance(kept, StoreUnavailable):
                        return kept
                    ref = answer.image_ref = kept
                self._db.add(answer)
        except IntegrityError:  # a parallel save for the same day won; its charge rolled back
            if ref is not None:  # but the store already has the bytes
                throw_away(self._db, self._user.id, [ref], self._now)
            return SaveError.ALREADY_DONE
        return Saved(answer.id, answer.expires_at)


def remove_photo(
    db: Session, user_id: uuid.UUID, answer_id: uuid.UUID, photos: Photos, now: datetime
) -> StoreUnavailable | None:
    """Lets go of an answer's photo early. The words stay, and so does the day: an answer that
    was only a photo is still an answer. Safe to repeat; without a photo it does nothing."""
    answer = Answers(db, user_id).hold(answer_id, now)
    if answer is None or answer.image_ref is None:
        return None
    refused = photos.remove(user_id, answer.image_ref, now)
    if refused is not None:
        return refused
    answer.image_ref = None
    if answer.kind is AnswerKind.BOTH:
        answer.kind = AnswerKind.TEXT
    return None


def _kind(has_text: bool, has_photo: bool) -> AnswerKind:
    if has_text and has_photo:
        return AnswerKind.BOTH
    return AnswerKind.IMAGE if has_photo else AnswerKind.TEXT
