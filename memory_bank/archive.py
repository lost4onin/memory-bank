"""The user's archive: answered and skipped days, newest first, grouped by month.
Text is decrypted here, for its owner only, and only to show it back to them."""

import itertools
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from memory_bank.answers import RETENTION
from memory_bank.crypto import CryptoError, EnvelopeCipher
from memory_bank.db.models import Answer, AnswerKind, Assignment, Question, User
from memory_bank.questions.tones import Tone
from memory_bank.today import local_day

PREVIEW = 140


@dataclass(frozen=True)
class Entry:
    day: date
    tone: Tone
    question: str
    answer_id: uuid.UUID | None
    text: str
    expires_in_days: int | None
    has_photo: bool = False
    photo_deleted: bool = False

    @property
    def skipped(self) -> bool:
        return self.answer_id is None

    @property
    def preview(self) -> str:
        return self.text if len(self.text) <= PREVIEW else self.text[: PREVIEW - 1] + "…"


@dataclass(frozen=True)
class Month:
    first_day: date
    entries: Sequence[Entry]


class Archive:
    def __init__(self, db: Session, user: User, now: datetime, cipher: EnvelopeCipher) -> None:
        self._db = db
        self._user = user
        self._now = now
        self._today = local_day(now, user.time_zone)
        self._cipher = cipher

    def _text(self, ciphertext: bytes | None) -> str:
        if ciphertext is None:
            return ""
        plain = self._cipher.decrypt(self._user.id, ciphertext)
        return "" if isinstance(plain, CryptoError) else plain.decode()

    def entries(self, *criteria: Any) -> list[Entry]:
        rows = self._db.execute(
            select(Assignment, Question, Answer)
            .join(Question, Question.id == Assignment.question_id)
            .outerjoin(
                Answer,
                and_(Answer.assignment_id == Assignment.id, Answer.user_id == self._user.id),
            )
            .where(
                Assignment.user_id == self._user.id,
                or_(
                    Answer.expires_at > self._now,
                    and_(
                        Answer.id.is_(None),
                        Assignment.skipped_at.is_not(None),
                        Assignment.assigned_on > self._today - RETENTION,
                    ),
                ),
                *criteria,
            )
            .order_by(Assignment.assigned_on.desc())
        )
        return [
            Entry(
                day=assignment.assigned_on,
                tone=question.tone,
                question=question.text,
                answer_id=None if answer is None else answer.id,
                text="" if answer is None else self._text(answer.text_ciphertext),
                expires_in_days=None
                if answer is None
                else (local_day(answer.expires_at, self._user.time_zone) - self._today).days,
                has_photo=answer is not None and answer.image_ref is not None,
                photo_deleted=answer is not None
                and answer.kind is AnswerKind.IMAGE
                and answer.image_ref is None,
            )
            for assignment, question, answer in rows
        ]

    def entry(self, answer_id: uuid.UUID) -> Entry | None:
        found = self.entries(Answer.id == answer_id)
        return found[0] if found else None

    def year_ago(self) -> Entry | None:
        """The answer written on this calendar day last year (29 February looks back
        to the 28th), while retention still keeps it."""
        try:
            then = self._today.replace(year=self._today.year - 1)
        except ValueError:
            then = self._today.replace(year=self._today.year - 1, day=28)
        found = [e for e in self.entries(Assignment.assigned_on == then) if not e.skipped]
        return found[0] if found else None

    def months(self, query: str = "") -> list[Month]:
        """Entries grouped by month. A query keeps entries whose question or answer
        contains it, ignoring case; it runs on decrypted text, inside this user's rows."""
        needle = query.strip().casefold()
        entries = [
            e
            for e in self.entries()
            if needle in e.question.casefold() or needle in e.text.casefold()
        ]
        grouped = itertools.groupby(entries, key=lambda e: e.day.replace(day=1))
        return [Month(first_day=month, entries=list(entries)) for month, entries in grouped]
