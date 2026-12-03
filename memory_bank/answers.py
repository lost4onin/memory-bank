"""Saving today's answer: sealed with the owner's key, kept for 366 days, and safe to
retry (the client's idempotency key finds an earlier save instead of making a new one)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from memory_bank.crypto import EnvelopeCipher
from memory_bank.db.models import Answer, AnswerKind, User
from memory_bank.db.repos import Answers
from memory_bank.today import TodayService

RETENTION = timedelta(days=366)
MAX_TEXT = 5000


class SaveError(StrEnum):
    EMPTY = "empty"
    TOO_LONG = "too_long"
    NO_QUESTION = "no_question"
    ALREADY_DONE = "already_done"


@dataclass(frozen=True)
class Saved:
    answer_id: uuid.UUID
    expires_at: datetime


class AnswerService:
    def __init__(self, db: Session, user: User, now: datetime, cipher: EnvelopeCipher) -> None:
        self._db = db
        self._user = user
        self._now = now
        self._cipher = cipher
        self._answers = Answers(db, user.id)

    def save_text(self, text: str, client_key: uuid.UUID) -> Saved | SaveError:
        earlier = self._answers.by_client_key(client_key)
        if earlier is not None:
            return Saved(earlier.id, earlier.expires_at)
        text = text.strip()
        if not text:
            return SaveError.EMPTY
        if len(text) > MAX_TEXT:
            return SaveError.TOO_LONG
        today = TodayService(self._db, self._user, self._now).get()
        if today is None:
            return SaveError.NO_QUESTION
        if today.answered or today.skipped:
            return SaveError.ALREADY_DONE
        answer = Answer(
            id=uuid.uuid4(),
            user_id=self._user.id,
            question_id=today.question_id,
            assignment_id=today.assignment_id,
            kind=AnswerKind.TEXT,
            text_ciphertext=self._cipher.encrypt(self._user.id, text.encode()),
            client_key=client_key,
            created_at=self._now,
            expires_at=self._now + RETENTION,
        )
        try:
            with self._db.begin_nested():
                self._db.add(answer)
        except IntegrityError:  # a parallel save for the same day won
            return SaveError.ALREADY_DONE
        return Saved(answer.id, answer.expires_at)
