"""Repositories for user data. Each one is scoped to a single user by construction."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import cast

from sqlalchemy import delete, exists, select

from memory_bank.db.models import Answer, Assignment, PushSubscription, Question, Report
from memory_bank.db.scoped import UserScopedRepository
from memory_bank.questions.picker import Seen
from memory_bank.streak import Logged


class Assignments(UserScopedRepository[Assignment]):
    model = Assignment

    def on(self, day: date) -> Assignment | None:
        return self._first(Assignment.assigned_on == day)

    def history(self) -> Sequence[Seen]:
        rows = self._session.execute(
            select(Assignment.question_id, Question.tone, Assignment.assigned_on)
            .join(Question, Question.id == Assignment.question_id)
            .where(Assignment.user_id == self._user_id)
        )
        return [Seen(question_id=q, tone=t, assigned_on=d) for q, t, d in rows]

    def log(self, since: date) -> list[Logged]:
        rows = self._session.execute(
            select(Assignment.assigned_on, Assignment.skipped_at, Answer.id)
            .outerjoin(
                Answer,
                (Answer.assignment_id == Assignment.id) & (Answer.user_id == self._user_id),
            )
            .where(Assignment.user_id == self._user_id, Assignment.assigned_on >= since)
        )
        return [
            Logged(day, answer is not None, skipped is not None) for day, skipped, answer in rows
        ]

    def add(self, question_id: int, day: date) -> Assignment:
        row = Assignment(user_id=self._user_id, question_id=question_id, assigned_on=day)
        self._session.add(row)
        return row


class Answers(UserScopedRepository[Answer]):
    model = Answer

    def for_assignment(self, assignment_id: int) -> Answer | None:
        return self._first(Answer.assignment_id == assignment_id)

    def by_client_key(self, client_key: uuid.UUID) -> Answer | None:
        return self._first(Answer.client_key == client_key)

    def photo_ref(self, answer_id: uuid.UUID, now: datetime) -> str | None:
        """The photo of an answer this user still keeps."""
        answer = self._first(Answer.id == answer_id, Answer.expires_at > now)
        return None if answer is None else answer.image_ref

    def hold(self, answer_id: uuid.UUID, now: datetime) -> Answer | None:
        """An answer still kept, locked until the transaction ends: of two taps at once, the
        second waits and sees what the first changed."""
        query = self._select().where(Answer.id == answer_id, Answer.expires_at > now)
        return cast("Answer | None", self._session.scalar(query.with_for_update()))


class Reports(UserScopedRepository[Report]):
    model = Report

    def question_ids(self) -> set[int]:
        return set(
            self._session.scalars(select(Report.question_id).where(Report.user_id == self._user_id))
        )

    def add(self, question_id: int, now: datetime) -> None:
        if question_id not in self.question_ids():
            self._session.add(
                Report(user_id=self._user_id, question_id=question_id, created_at=now)
            )


class PushSubscriptions(UserScopedRepository[PushSubscription]):
    model = PushSubscription

    def remove(self, endpoint: str) -> None:
        self._session.execute(
            delete(PushSubscription).where(
                PushSubscription.user_id == self._user_id, PushSubscription.endpoint == endpoint
            )
        )

    def replace(self, endpoint: str, keys_ciphertext: bytes, now: datetime) -> None:
        """One row per endpoint: a browser that subscribes again gets fresh keys."""
        self.remove(endpoint)
        self._session.add(
            PushSubscription(
                user_id=self._user_id,
                endpoint=endpoint,
                keys_ciphertext=keys_ciphertext,
                created_at=now,
            )
        )

    def exist(self) -> bool:
        query = select(exists().where(PushSubscription.user_id == self._user_id))
        return bool(self._session.scalar(query))
